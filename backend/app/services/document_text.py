"""Extract and chunk text while keeping locators in the original source."""
import re
from io import BytesIO
from zipfile import ZipFile

import docx
from pypdf import PdfReader

CHUNKING = {"version": "structure-v1", "max_chars": 550, "overlap_chars": 80, "max_words": 120}
MAX_EXTRACTED_CHARS = 500_000
MAX_CHUNKS = 2_000


def _section(heading, text, kind, position, page=None):
    return {
        "section": heading[:255],
        "text": text,
        "page_number": page,
        "locator": {"kind": kind, "position": position},
    }


def _source_sections(data, file_type):
    if file_type == "pdf":
        pages = PdfReader(BytesIO(data)).pages
        if len(pages) > 500:
            raise ValueError("PDF exceeds the 500-page extraction limit.")
        for page, source in enumerate(pages, 1):
            yield _section(f"Page {page}", (source.extract_text() or "").strip(), "page", page, page)
    elif file_type == "docx":
        with ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > 2_000 or sum(member.file_size for member in members) > 40 * 1024 * 1024:
                raise ValueError("DOCX exceeds the archive expansion limit.")
        heading, start, paragraphs = "Introduction", 1, []
        for position, paragraph in enumerate(docx.Document(BytesIO(data)).paragraphs, 1):
            text = paragraph.text.strip()
            if not text:
                continue
            if paragraph.style and paragraph.style.name.startswith("Heading"):
                yield _section(heading, "\n\n".join(paragraphs), "paragraph", start)
                heading, start, paragraphs = text, position, []
            else:
                paragraphs.append(text)
        yield _section(heading, "\n\n".join(paragraphs), "paragraph", start)
    else:
        heading, start, lines = "General", 1, []
        for position, line in enumerate(data.decode("utf-8").splitlines(), 1):
            header = re.match(r"^ {0,3}#{1,6}\s+(.+?)\s*$", line)
            if header:
                yield _section(heading, "\n".join(lines).strip(), "line", start)
                heading, start, lines = header[1], position, []
            else:
                lines.append(line)
        yield _section(heading, "\n".join(lines).strip(), "line", start)


def extract_sections(data: bytes, file_type: str) -> list[dict]:
    sections, total = [], 0
    for section in _source_sections(data, file_type):
        if not section["text"]:
            continue
        total += len(section["text"])
        if total > MAX_EXTRACTED_CHARS:
            raise ValueError("Document exceeds the extracted-text limit.")
        sections.append(section)
    if not sections:
        raise ValueError("Document has no extractable text.")
    return sections


def chunk_sections(sections: list[dict]) -> list[dict]:
    chunks = []
    for section in sections:
        text = section["text"]
        start = 0
        while start < len(text):
            end = min(start + CHUNKING["max_chars"], len(text))
            words = list(re.finditer(r"\S+", text[start:end]))
            if len(words) > CHUNKING["max_words"]:
                end = start + words[CHUNKING["max_words"] - 1].end()
            if end < len(text):
                # Prefer paragraph boundaries, then word boundaries, without stalling on long words.
                for boundary in ("\n\n", "\n", " "):
                    split = text.rfind(boundary, start + (end - start) // 2, end)
                    if split >= 0:
                        end = split
                        break
            content = text[start:end].strip()
            if content:
                if len(chunks) == MAX_CHUNKS:
                    raise ValueError("Document exceeds the chunk limit.")
                chunks.append({
                    "chunk_index": len(chunks), "content": content, "token_count": len(content.split()),
                    "section_heading": section["section"], "page_number": section["page_number"],
                    "locator": {**section["locator"], "start_char": start, "end_char": end},
                    "chunking": CHUNKING,
                })
            if end == len(text):
                break
            start = max(start + 1, end - min(CHUNKING["overlap_chars"], (end - start) // 4))
    return chunks
