"""AI assistant (module 5): document indexing, retrieval and conversations.

Pipeline for each message (``send_message``):
1. the conversation must belong to the caller (others are indistinguishable from missing);
2. ``search_relevant_passages`` ranks chunks of *active* documents the caller's role may read
   using the same scoped document policy as the document endpoints and saved citations;
3. in personal mode, ``StudentContextService`` adds only records the caller is authorised to see;
4. the campus evidence pipeline validates complete excerpts, while personal answers use local templates;
5. both messages are stored with their citations and generation mode.
"""
import hashlib
import json
import re
import uuid
from dataclasses import asdict
from time import perf_counter
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import desc, false
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import settings
from app.core.tenancy import get_scope
from app.models.ai_assistant import (
    AssistantMode,
    Conversation,
    ConversationFeedback,
    Document,
    DocumentAccessPermission,
    DocumentAccessRule,
    DocumentChunk,
    Message,
    MessageRole,
)
from app.models.user import User
from app.schemas.ai_assistant import (
    DocumentChunkResponse,
    DocumentDetailResponse,
    DocumentResponse,
    MessageResponse,
    SuggestedQuestion,
)
from app.services.document_text import MAX_CHUNKS, chunk_sections, extract_sections
from app.services.embedding_service import EmbeddingService, EmbeddingUnavailable
from app.services.grounded_generation import GroundedAnswer, answer_from_evidence, blocked_question
from app.services.hybrid_search import chunk_item, hybrid_search
from app.services.llm_service import LLMService
from app.services.student_context_service import StudentContextService


class AIAssistantService:
    """
    Core conversational AI orchestration service.
    Manages RAG document indexing, access control, conversations, and dual-mode generation.
    """

    # -------------------------------------------------------------
    # Document RAG Indexing & Management
    # -------------------------------------------------------------

    @staticmethod
    def process_and_index_document(
        db: Session,
        title: str,
        category: str,
        file_bytes: bytes,
        file_name: str,
        file_type: str,
        description: Optional[str] = None,
        access_permission: str = DocumentAccessPermission.PUBLIC.value,
        created_by_user_id: Optional[int] = None,
    ) -> Document:
        """
        Full RAG pipeline:
        File bytes -> Text extraction -> Chunking -> Embedding generation -> DB persistence.
        """
        file_type = file_type.lower().lstrip(".")
        if len(file_bytes) > settings.MAX_UPLOAD_MB * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Document exceeds the upload limit.")
        try:
            sections = extract_sections(file_bytes, file_type)
            chunks_data = chunk_sections(sections)
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Document could not be indexed. Check its format and extraction limits.") from exc
        chunks = AIAssistantService._embed_chunks(chunks_data)

        # Create Document record
        doc = Document(
            title=title,
            category=category,
            description=description,
            file_name=file_name,
            file_type=file_type.lower().replace(".", ""),
            file_size_bytes=len(file_bytes),
            file_hash=hashlib.sha256(file_bytes).hexdigest(),
            content_raw=(file_bytes.decode("utf-8") if file_type in ("txt", "md", "markdown")
                         else "\n\n".join(section["text"] for section in sections)),
            source_sections=sections,
            index_version=uuid.uuid4().hex,
            chunk_count=len(chunks),
            access_permission=access_permission,
            is_active=True,
            indexed_at=utcnow(),
            created_by=created_by_user_id,
        )
        db.add(doc)
        db.flush()

        # Add default access rules based on permission
        if access_permission == DocumentAccessPermission.PUBLIC.value:
            for role in ["public", "student", "faculty", "mentor", "admin", "placement_officer"]:
                db.add(DocumentAccessRule(document_id=doc.id, role_name=role, can_read=True))
        elif access_permission == DocumentAccessPermission.AUTHENTICATED_STUDENT.value:
            for role in ["student", "faculty", "mentor", "admin", "placement_officer"]:
                db.add(DocumentAccessRule(document_id=doc.id, role_name=role, can_read=True))
        elif access_permission == DocumentAccessPermission.FACULTY_ONLY.value:
            for role in ["faculty", "admin"]:
                db.add(DocumentAccessRule(document_id=doc.id, role_name=role, can_read=True))
        else:
            db.add(DocumentAccessRule(document_id=doc.id, role_name="admin", can_read=True, can_edit=True))

        AIAssistantService._store_chunks(db, doc, doc.index_version, chunks)
        db.commit()
        db.refresh(doc)
        return doc

    @staticmethod
    def _embed_chunks(chunks: list[dict]) -> list[dict]:
        try:
            profile = EmbeddingService.profile()
            return [
                {**chunk, "embedding_profile": asdict(profile), "embedding_vector": EmbeddingService.generate_embedding(
                    f"{chunk['section_heading'] or ''} {chunk['content']}".strip(), profile
                )}
                for chunk in chunks
            ]
        except EmbeddingUnavailable as exc:
            raise HTTPException(status_code=503, detail="The configured embedding provider is unavailable.") from exc

    @staticmethod
    def _store_chunks(db: Session, doc: Document, index_version: str, chunks: list[dict]) -> None:
        document_version = doc.file_hash or "legacy:" + hashlib.sha256(
            json.dumps([chunk["content"] for chunk in chunks]).encode("utf-8")
        ).hexdigest()
        for chunk in chunks:
            db.add(DocumentChunk(
                document_id=doc.id, university_id=doc.university_id, index_version=index_version,
                chunk_index=chunk["chunk_index"], content=chunk["content"], token_count=chunk["token_count"],
                section_heading=chunk["section_heading"], page_number=chunk["page_number"],
                metadata_json={
                    "document_version": document_version,
                    "locator": chunk["locator"],
                    "chunking": chunk["chunking"],
                    "embedding_profile": chunk["embedding_profile"],
                },
                embedding_vector=chunk["embedding_vector"],
            ))

    @staticmethod
    def _reindex_chunks(db: Session, doc: Document) -> list[dict]:
        try:
            if doc.source_sections:
                return chunk_sections(doc.source_sections)
            if doc.file_type in ("txt", "md", "markdown"):
                return chunk_sections(extract_sections((doc.content_raw or "").encode(), doc.file_type))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Document exceeds extraction or chunking limits.") from exc

        # Old binary uploads retained extracted chunks, but no source binary or structured text.
        old_chunks = db.query(DocumentChunk).filter(
            DocumentChunk.document_id == doc.id, DocumentChunk.university_id == doc.university_id,
            DocumentChunk.index_version == doc.index_version,
        ).order_by(DocumentChunk.chunk_index, DocumentChunk.id).limit(MAX_CHUNKS + 1).all()
        if not old_chunks or len(old_chunks) > MAX_CHUNKS:
            raise HTTPException(status_code=422, detail="Source locators are unavailable or exceed limits. Upload the original document.")
        return [
            {
                "chunk_index": position, "content": chunk.content, "token_count": chunk.token_count,
                "section_heading": chunk.section_heading,
                "page_number": chunk.page_number if doc.file_type == "pdf" else None,
                "locator": (chunk.metadata_json or {}).get("locator") or {
                    "kind": "legacy_page" if doc.file_type == "pdf" and chunk.page_number else "legacy_section",
                    "position": chunk.page_number if doc.file_type == "pdf" and chunk.page_number else position + 1,
                },
                "chunking": (chunk.metadata_json or {}).get("chunking") or {"version": "legacy-preserved"},
            }
            for position, chunk in enumerate(old_chunks)
        ]

    @staticmethod
    def reindex_document(db: Session, document_id: int) -> Document:
        """Build a complete index, then publish it only if the starting version is still current."""
        doc = db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")

        old_version, new_version = doc.index_version, uuid.uuid4().hex
        chunks = AIAssistantService._embed_chunks(AIAssistantService._reindex_chunks(db, doc))
        updated = db.query(Document).filter(
            Document.id == doc.id, Document.university_id == doc.university_id, Document.index_version == old_version,
        ).update({
            Document.index_version: new_version, Document.chunk_count: len(chunks), Document.indexed_at: utcnow(),
        }, synchronize_session=False)
        if updated != 1:
            db.rollback()
            raise HTTPException(status_code=409, detail="Document changed while indexing. Retry with the current version.")

        AIAssistantService._store_chunks(db, doc, new_version, chunks)
        db.flush()
        db.query(DocumentChunk).filter(
            DocumentChunk.document_id == doc.id, DocumentChunk.university_id == doc.university_id,
            DocumentChunk.index_version == old_version,
        ).delete(synchronize_session=False)
        db.commit()
        db.refresh(doc)
        return doc

    @staticmethod
    def delete_document(db: Session, document_id: int) -> bool:
        doc = db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")
        db.delete(doc)
        db.commit()
        return True

    @staticmethod
    def list_documents(
        db: Session,
        user: User,
        category: Optional[str] = None,
        search: Optional[str] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> List[Document]:
        query = db.query(Document).filter(*AIAssistantService._document_read_filters(db, user))
        if category:
            query = query.filter(Document.category == category)
        if search:
            query = query.filter(Document.title.ilike(f"%{search}%"))
        return query.order_by(desc(Document.created_at)).offset(skip).limit(limit).all()

    @staticmethod
    def get_document(db: Session, user: User, document_id: int) -> DocumentDetailResponse:
        authorized = db.query(Document).filter(
            *AIAssistantService._document_read_filters(db, user), Document.id == document_id,
        )
        doc = authorized.first()
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")
        chunks = AIAssistantService._readable_chunks(db, user).filter(
            Document.id == document_id, DocumentChunk.index_version == doc.index_version,
        ).order_by(DocumentChunk.chunk_index).all()
        return DocumentDetailResponse(
            **DocumentResponse.model_validate(doc).model_dump(), chunks=chunks, access_rules=doc.access_rules,
        )

    @staticmethod
    def allowed_permissions(user_role: str) -> List[str]:
        """Document access levels. "PUBLIC" means every member of the university (never the open internet)."""
        allowed = []
        if user_role in ["student", "faculty", "mentor", "admin", "placement_officer"]:
            allowed += [DocumentAccessPermission.PUBLIC.value, DocumentAccessPermission.AUTHENTICATED_STUDENT.value]
        if user_role in ["faculty", "mentor", "admin"]:
            allowed.append(DocumentAccessPermission.FACULTY_ONLY.value)
        if user_role == "admin":
            allowed.append(DocumentAccessPermission.ADMIN_ONLY.value)
        return allowed

    @staticmethod
    def _document_read_filters(db: Session, user: User):
        scope = get_scope(db)
        if (
            not user.is_active or user.university_id is None or scope is None
            or scope.bypass or scope.platform or scope.tenant_id != user.university_id
            or scope.user_id != user.id or scope.role != user.role
        ):
            return (false(),)
        return (
            Document.university_id == user.university_id,
            Document.is_active.is_(True),
            Document.access_permission.in_(AIAssistantService.allowed_permissions(user.role)),
        )

    @staticmethod
    def _readable_chunks(db: Session, user: User):
        return db.query(DocumentChunk).join(Document, DocumentChunk.document_id == Document.id).filter(
            *AIAssistantService._document_read_filters(db, user),
            DocumentChunk.university_id == user.university_id,
            DocumentChunk.index_version.is_not_distinct_from(Document.index_version),
        )

    @staticmethod
    def search_relevant_passages(
        db: Session,
        query: str,
        user: User,
        top_k: int = 4,
        min_threshold: float = 0.28,
        diagnostics: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieve authorized passages with the existing response shape."""
        readable = AIAssistantService._readable_chunks(db, user)
        ranking_info = diagnostics if diagnostics is not None else {}
        mode = settings.RETRIEVAL_MODE
        if mode == "hybrid" or (mode == "auto" and db.get_bind().dialect.name == "postgresql"):
            ranked = hybrid_search(readable, query, top_k, ranking_info)
        else:
            items = [
                chunk_item(*row, with_embedding=True)
                for row in readable.add_columns(Document.title, Document.category)
            ]
            ranking_info.update(strategy="legacy", reranker="disabled")
            ranked = EmbeddingService.rank_chunks(query, items, top_k=top_k, min_threshold=min_threshold)

        results = []
        for item, score in ranked:
            public_chunk = {key: value for key, value in item.items() if key not in ("embedding_vector", "embedding_profile")}
            results.append({
                "chunk": public_chunk,
                "score": score,
                "document_title": item["document_title"],
                "category": item["category"],
            })
        return results

    @staticmethod
    def _current_sources(db: Session, user: User, references: list[dict]) -> dict:
        chunk_ids = {ref["chunk_id"] for ref in references if type(ref.get("chunk_id")) is int}
        if not chunk_ids:
            return {}
        rows = AIAssistantService._readable_chunks(db, user).filter(DocumentChunk.id.in_(chunk_ids)).add_columns(
            Document.title, Document.category, Document.access_permission, Document.file_hash,
        ).populate_existing()
        return {row[0].id: row for row in rows}

    @staticmethod
    def _matches_source(ref: dict, current: tuple | None) -> bool:
        if not current:
            return False
        chunk, _, _, _, file_hash = current
        version = ref.get("document_version")
        return (
            chunk.document_id == ref.get("document_id")
            and chunk.index_version == ref.get("index_version")
            and (chunk.metadata_json or {}).get("document_version") == version
            and (chunk.index_version is None or file_hash is None or file_hash == version)
        )

    @staticmethod
    def open_citation(db: Session, user: User, reference: dict) -> DocumentChunkResponse:
        current = AIAssistantService._current_sources(db, user, [reference]).get(reference["chunk_id"])
        if not AIAssistantService._matches_source(reference, current):
            raise HTTPException(status_code=404, detail="Source is unavailable.")
        return DocumentChunkResponse.model_validate(current[0]).model_copy(update={"metadata_json": None})

    @staticmethod
    def answer_documents(db: Session, user: User, question: str, top_k: int = 4, *, force_local: bool = False) -> GroundedAnswer:
        if blocked := blocked_question(question):
            return blocked
        from app.services.assistant_privacy import private_prompt

        if private_prompt(db, user, question):
            force_local = True
            if settings.EMBEDDING_PROVIDER != "lexical":
                return GroundedAnswer("Please remove personal records and ask about the document topic alone.")
        # Generic campus qualifiers can displace the primary policy section in a small lexical index.
        # Keep the original question for security checks, grounding and semantic retrieval.
        lookup = question
        if settings.EMBEDDING_PROVIDER == "lexical":
            lookup = re.sub(r"\bthe (?:university|campus|college)(?:'s)? (?=\w+ polic(?:y|ies)\b)", "the ", question, flags=re.I)
        retrieved = AIAssistantService.search_relevant_passages(db, lookup, user, top_k=top_k)
        refs = [{**p["chunk"], "chunk_id": p["chunk"]["id"]} for p in retrieved]
        current = AIAssistantService._current_sources(db, user, refs)
        authorized = []
        for ref, hit in zip(refs, retrieved, strict=True):
            resolved = current.get(ref["chunk_id"])
            if AIAssistantService._matches_source(ref, resolved):
                chunk, title, category, permission, _ = resolved
                authorized.append({
                    "chunk": chunk_item(chunk, title, category, with_embedding=False),
                    "document_title": title, "category": category, "score": hit["score"],
                    "access_permission": permission,
                })
        if not force_local and settings.GEMINI_ALLOW_EGRESS and authorized:
            force_local = private_prompt(db, user, " ".join(hit["chunk"]["content"] for hit in authorized))
        answer = (answer_from_evidence(question, authorized, user.university_id, force_local=True) if force_local
                  else answer_from_evidence(question, authorized, user.university_id))
        current = AIAssistantService._current_sources(db, user, answer.citations)
        if any(not AIAssistantService._matches_source(ref, current.get(ref["chunk_id"])) for ref in answer.citations):
            return GroundedAnswer(provider_output=answer.provider_output)
        return answer

    # -------------------------------------------------------------
    # Conversation Management
    # -------------------------------------------------------------

    @staticmethod
    def _messages_with_unavailable_sources(db: Session, user: User, messages: List[Message]) -> set[int]:
        sources = [source for message in messages for source in message.sources_json or []]
        current = AIAssistantService._current_sources(db, user, sources)
        legacy_ids = {source.get("document_id") for source in sources if source.get("chunk_id") is None}
        readable_legacy = {
            doc_id for (doc_id,) in db.query(Document.id).filter(
                *AIAssistantService._document_read_filters(db, user),
                Document.id.in_(legacy_ids),
            )
        } if legacy_ids else set()
        return {
            message.id for message in messages if any(
                not AIAssistantService._matches_source(source, current.get(source["chunk_id"]))
                if source.get("chunk_id") is not None else source.get("document_id") not in readable_legacy
                for source in message.sources_json or []
            )
        }

    @staticmethod
    def visible_messages(db: Session, user: User, messages: List[Message]) -> List[MessageResponse]:
        unavailable = AIAssistantService._messages_with_unavailable_sources(db, user, messages)
        return [
            MessageResponse(
                id=message.id,
                conversation_id=message.conversation_id,
                role=message.role,
                content=("This answer is unavailable because access to its sources changed."
                         if message.id in unavailable else message.content),
                sources_json=[
                    source for source in message.sources_json or []
                    if not source.get("history_only")
                ] if message.id not in unavailable else [],
                generation_mode=message.generation_mode,
                token_count=message.token_count,
                processing_time_ms=message.processing_time_ms,
                created_at=message.created_at,
            )
            for message in messages
        ]

    @staticmethod
    def get_or_create_conversation(
        db: Session,
        session_id: Optional[str] = None,
        mode: str = AssistantMode.PUBLIC_MODE_A.value,
        user: Optional[User] = None,
        title: Optional[str] = "New Conversation",
    ) -> Conversation:
        if user is None:
            raise HTTPException(status_code=401, detail="Sign in to use the Instella assistant.")
        new_session_id = str(uuid.uuid4())  # never adopt a client-supplied id (prevents session hijack)
        conv = Conversation(
            session_id=new_session_id,
            user_id=user.id if user else None,
            mode=mode,
            title=title or ("Personal Assistant" if mode == AssistantMode.PERSONAL_MODE_B.value else "Campus Assistant"),
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)
        return conv

    @staticmethod
    def list_user_conversations(
        db: Session,
        user: Optional[User] = None,
        session_id: Optional[str] = None,
        limit: int = 20,
    ) -> List[Conversation]:
        if not user:
            return []
        query = db.query(Conversation).filter(Conversation.user_id == user.id)

        conversations = query.order_by(desc(Conversation.updated_at)).limit(limit).all()
        # Annotate with message count and latest message preview
        latest_by_conversation = {}
        for c in conversations:
            messages = db.query(Message).filter(Message.conversation_id == c.id)
            c.messages_count = messages.count()
            latest = messages.order_by(desc(Message.created_at), desc(Message.id)).first()
            if latest:
                latest_by_conversation[c.id] = latest
        previews = AIAssistantService.visible_messages(db, user, list(latest_by_conversation.values()))
        previews_by_conversation = {message.conversation_id: message.content[:60] for message in previews}
        for c in conversations:
            c.latest_message = previews_by_conversation.get(c.id)
        return conversations

    @staticmethod
    def delete_conversation(db: Session, conversation_id: int, user: Optional[User] = None) -> bool:
        conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
        if not conv or not user or conv.user_id != user.id:
            raise HTTPException(status_code=404, detail="Conversation not found")
        db.delete(conv)
        db.commit()
        return True

    # -------------------------------------------------------------
    # Message Dispatch & Generation
    # -------------------------------------------------------------

    @staticmethod
    def send_message(
        db: Session,
        conversation_id: int,
        user_message: str,
        current_user: Optional[User] = None,
        target_student_id: Optional[int] = None,
    ) -> Tuple[Message, Message]:
        """
        Processes user query, conducts RAG / personal context grounding,
        invokes LLMService, and persists both User and Assistant messages.
        """
        conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
        if not conv or not current_user or conv.user_id != current_user.id:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if len(user_message) > 4000:
            raise HTTPException(status_code=422, detail="Message is too long (4,000 characters maximum).")
        start = perf_counter()

        # Stage the user message without holding a database write lock during generation.
        user_msg = Message(
            conversation_id=conv.id,
            role=MessageRole.USER.value,
            content=user_message,
            token_count=len(user_message.split()),
            created_at=utcnow(),
        )
        db.add(user_msg)

        # Update conversation title if still default
        if conv.title == "New Conversation" or conv.title == "Campus Assistant" or conv.title == "Personal Assistant":
            clean_title = user_message[:45].strip()
            if len(user_message) > 45:
                clean_title += "..."
            conv.title = clean_title

        conv.updated_at = utcnow()

        # Personal mode remains local. Campus generation receives a new, scoped evidence set for every turn.
        if conv.mode == AssistantMode.PERSONAL_MODE_B.value:
            student_context = StudentContextService.get_authorized_student_context(
                db=db,
                current_user=current_user,
                target_student_id=target_student_id,
            )
            answer = GroundedAnswer(content=LLMService.personal_response(user_message, student_context))
        else:
            answer = AIAssistantService.answer_documents(db, current_user, user_message)
        assistant_msg = Message(
            conversation_id=conv.id,
            role=MessageRole.ASSISTANT.value,
            content=answer.content,
            sources_json=answer.citations,
            generation_mode=answer.generation_mode,
            token_count=(answer.provider_output.output_tokens
                         if answer.generation_mode == "llm" and answer.provider_output
                         and answer.provider_output.output_tokens is not None else len(answer.content.split())),
            processing_time_ms=round((perf_counter() - start) * 1000, 2),
        )
        db.add(assistant_msg)
        db.commit()
        db.refresh(assistant_msg)

        return user_msg, assistant_msg

    # -------------------------------------------------------------
    # Feedback & Suggested Questions
    # -------------------------------------------------------------

    @staticmethod
    def record_feedback(
        db: Session,
        message_id: int,
        is_helpful: bool,
        feedback_text: Optional[str] = None,
        user: Optional[User] = None,
    ) -> ConversationFeedback:
        msg = db.query(Message).filter(Message.id == message_id).first()
        if not msg or not user or not msg.conversation or msg.conversation.user_id != user.id:
            raise HTTPException(status_code=404, detail="Message not found")

        feedback = ConversationFeedback(
            conversation_id=msg.conversation_id,
            message_id=msg.id,
            user_id=user.id if user else None,
            is_helpful=is_helpful,
            feedback_text=feedback_text,
        )
        db.add(feedback)
        db.commit()
        db.refresh(feedback)
        return feedback

    @staticmethod
    def get_suggested_questions(mode: str) -> List[SuggestedQuestion]:
        """Provides quick-launch exploration prompts for both modes."""
        if mode == AssistantMode.PERSONAL_MODE_B.value:
            return [
                SuggestedQuestion(
                    category="Attendance",
                    prompt="What is my attendance breakdown across all subjects?",
                    mode="PERSONAL_MODE_B",
                ),
                SuggestedQuestion(
                    category="Academic Progress",
                    prompt="Summarize my CGPA, CIA test average, and backlog status.",
                    mode="PERSONAL_MODE_B",
                ),
                SuggestedQuestion(
                    category="Career Readiness",
                    prompt="What skills am I missing for my target Software Developer role?",
                    mode="PERSONAL_MODE_B",
                ),
                SuggestedQuestion(
                    category="Study Plan",
                    prompt="Generate a personalized weekly study schedule based on my current academic metrics.",
                    mode="PERSONAL_MODE_B",
                ),
            ]
        else:
            return [
                SuggestedQuestion(
                    category="Campus Policy",
                    prompt="What are the official university attendance requirements and condonation rules?",
                    mode="PUBLIC_MODE_A",
                ),
                SuggestedQuestion(
                    category="Examinations",
                    prompt="What is the continuous internal assessment (CIA) passing threshold?",
                    mode="PUBLIC_MODE_A",
                ),
                SuggestedQuestion(
                    category="Placements",
                    prompt="What are the eligibility criteria and backlog rules for campus recruitment drives?",
                    mode="PUBLIC_MODE_A",
                ),
                SuggestedQuestion(
                    category="Programming Help",
                    prompt="How do I implement binary search in Python with optimal time complexity?",
                    mode="PUBLIC_MODE_A",
                ),
                SuggestedQuestion(
                    category="Interview Prep",
                    prompt="Give me key preparation advice for full-stack engineering technical interviews.",
                    mode="PUBLIC_MODE_A",
                ),
            ]
