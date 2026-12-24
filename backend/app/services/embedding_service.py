"""Versioned embeddings and ranking for an already authorized corpus."""
import hashlib
import math
import re
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Tuple

import httpx

from app.core.config import settings


@dataclass(frozen=True)
class EmbeddingProfile:
    provider: str
    model: str
    revision: str
    dimensions: int


class EmbeddingUnavailable(ValueError):
    pass


LEXICAL_PROFILE = EmbeddingProfile("lexical", "lexical-hash-128", "v1", 128)
BGE_SMALL_MODEL = "BAAI/bge-small-en-v1.5"


class EmbeddingService:
    """
    Lexical vectors and optional versioned provider vectors.

    EMBEDDING_PROVIDER=lexical (default): a 128-dimension hashed term-frequency vector (unigrams + bigrams).
        This is LEXICAL retrieval — it matches words, not meaning. It is not a semantic embedding.
    EMBEDDING_PROVIDER=openai_compatible | ollama: real semantic embeddings from the configured model.
        Changing provider requires reindexing documents (vectors of different models are not comparable).
    """

    DIMENSION = 128

    @staticmethod
    def profile() -> EmbeddingProfile:
        if settings.EMBEDDING_PROVIDER == "lexical":
            return LEXICAL_PROFILE
        model = settings.EMBEDDING_MODEL
        revision = settings.EMBEDDING_MODEL_REVISION
        dimensions = settings.EMBEDDING_DIMENSIONS
        if not (model and revision and dimensions and dimensions > 0):
            raise EmbeddingUnavailable("Configure the embedding model, revision and dimensions.")
        if model == BGE_SMALL_MODEL and dimensions != 384:
            raise EmbeddingUnavailable("BGE-small-en-v1.5 requires 384 dimensions.")
        return EmbeddingProfile(settings.EMBEDDING_PROVIDER, model, revision, dimensions)

    @classmethod
    def provider_label(cls) -> str:
        try:
            profile = cls.profile()
        except EmbeddingUnavailable:
            return "lexical fallback (embedding configuration incomplete)"
        if profile == LEXICAL_PROFILE:
            return "lexical-hash-128 (keyword retrieval, not semantic)"
        return f"{profile.provider}:{profile.model}@{profile.revision}"

    @staticmethod
    def valid_vector(vector, dimensions: int) -> bool:
        return (
            isinstance(vector, list) and len(vector) == dimensions
            and all(type(value) in (float, int) and -1e20 <= value <= 1e20 for value in vector)
            and any(vector)
        )

    @classmethod
    def generate_embedding(cls, text: str, profile: EmbeddingProfile | None = None) -> List[float]:
        profile = profile or cls.profile()
        if profile == LEXICAL_PROFILE:
            return cls._lexical_vector(text)
        try:
            vector = cls._remote_embedding(text, profile)
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise EmbeddingUnavailable("Embedding provider failed or returned an invalid response.") from exc
        if not cls.valid_vector(vector, profile.dimensions):
            raise EmbeddingUnavailable("Embedding provider returned an invalid vector.")
        return vector

    @staticmethod
    def _remote_embedding(text: str, profile: EmbeddingProfile) -> List[float]:
        base = settings.EMBEDDING_BASE_URL or ("http://localhost:11434" if profile.provider == "ollama" else "")
        url = httpx.URL(base)
        if url.scheme not in ("http", "https") or not url.host:
            raise EmbeddingUnavailable("Configure an explicit embedding endpoint.")
        if url.host not in ("localhost", "127.0.0.1", "::1") and not settings.EMBEDDING_ALLOW_REMOTE:
            raise EmbeddingUnavailable("Remote embedding egress is disabled.")
        base = base.rstrip("/")
        with httpx.Client(timeout=30, trust_env=False, follow_redirects=False) as client:
            if profile.provider == "openai_compatible":
                headers = {}
                if settings.EMBEDDING_API_KEY:
                    headers["Authorization"] = f"Bearer {settings.EMBEDDING_API_KEY}"
                response = client.post(f"{base}/embeddings", headers=headers,
                                       json={"model": profile.model, "input": text[:8000]})
                response.raise_for_status()
                return response.json()["data"][0]["embedding"]
            response = client.post(f"{base}/api/embeddings", json={"model": profile.model, "prompt": text[:8000]})
            response.raise_for_status()
            return response.json()["embedding"]

    @classmethod
    def matches_profile(cls, item: dict, profile: EmbeddingProfile) -> bool:
        return item.get("embedding_profile") == asdict(profile) and cls.valid_vector(
            item.get("embedding_vector"), profile.dimensions
        )

    @classmethod
    def _lexical_vector(cls, text: str) -> List[float]:
        """Hashed term-frequency vector (lexical). See class docstring."""
        vector = [0.0] * cls.DIMENSION
        if not text:
            return vector

        # Preprocess text
        tokens = re.findall(r"\b[a-zA-Z0-9_\-\.]{2,}\b", text.lower())
        if not tokens:
            return vector

        # Calculate token frequencies
        term_freqs: Dict[str, int] = {}
        for token in tokens:
            term_freqs[token] = term_freqs.get(token, 0) + 1

        # Also add bigrams for local phrase semantics
        for i in range(len(tokens) - 1):
            bigram = f"{tokens[i]}_{tokens[i+1]}"
            term_freqs[bigram] = term_freqs.get(bigram, 0) + 1

        # Hash each term into vector dimensions with positive weights
        for term, freq in term_freqs.items():
            weight = 1.0 + math.log(freq)
            h = int(hashlib.md5(term.encode("utf-8")).hexdigest(), 16)
            idx = h % cls.DIMENSION
            vector[idx] += weight

        # L2 Normalization
        norm = math.sqrt(sum(x * x for x in vector))
        if norm > 1e-9:
            vector = [round(x / norm, 6) for x in vector]

        return vector

    @staticmethod
    def cosine_similarity(v1: List[float], v2: List[float]) -> float:
        """Calculate cosine similarity between two dense vectors."""
        if not v1 or not v2 or len(v1) != len(v2):
            return 0.0

        dot_product = sum(a * b for a, b in zip(v1, v2, strict=False))
        norm1 = math.sqrt(sum(a * a for a in v1))
        norm2 = math.sqrt(sum(b * b for b in v2))

        if norm1 < 1e-9 or norm2 < 1e-9:
            return 0.0

        return max(0.0, min(1.0, dot_product / (norm1 * norm2)))

    @classmethod
    def rank_chunks(
        cls,
        query: str,
        chunks_with_embeddings: List[Dict[str, Any]],
        top_k: int = 4,
        min_threshold: float = 0.15,
    ) -> List[Tuple[Dict[str, Any], float]]:
        """
        Rank a collection of chunks against a query embedding.
        Blends dense vector cosine similarity with lexical keyword overlap.
        Returns list of (chunk_dict, similarity_score) sorted descending.
        """
        if not chunks_with_embeddings:
            return []
        profile = LEXICAL_PROFILE
        try:
            configured = cls.profile()
            if configured != LEXICAL_PROFILE and all(cls.matches_profile(item, configured) for item in chunks_with_embeddings):
                query_vec = cls.generate_embedding(query, configured)
                profile = configured
            else:
                query_vec = cls._lexical_vector(query)
        except EmbeddingUnavailable:
            query_vec = cls._lexical_vector(query)
        scored: List[Tuple[Dict[str, Any], float]] = []

        # Extract meaningful query keywords (length >= 3, excluding common stopwords)
        stopwords = {"what", "when", "where", "which", "who", "whom", "this", "that", "these", "those", "from", "with", "have", "been", "does", "about"}
        raw_terms = re.findall(r"\b[a-zA-Z0-9]{3,}\b", query.lower())
        query_terms = [t for t in raw_terms if t not in stopwords]

        for item in chunks_with_embeddings:
            heading = item.get("section_heading") or ""
            content = item["content"]
            if profile != LEXICAL_PROFILE or cls.matches_profile(item, profile):
                emb = item["embedding_vector"]
            else:
                emb = cls._lexical_vector(f"{heading} {content}".strip())
            sim = cls.cosine_similarity(query_vec, emb)
            content_lower = f"{content} {heading}".lower()
            matching_terms = sum(1 for t in query_terms if t in content_lower)

            if query_terms:
                lexical_ratio = matching_terms / len(query_terms)
                # Weighted blend: 60% vector similarity + 40% lexical keyword overlap
                blended_score = round(0.60 * sim + 0.40 * lexical_ratio, 4)
            else:
                blended_score = round(sim, 4)

            if blended_score >= min_threshold:
                scored.append((item, blended_score))

        scored.sort(key=lambda result: (-result[1], result[0]["id"]))
        return scored[:top_k]
