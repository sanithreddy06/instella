from io import BytesIO
from types import SimpleNamespace

import docx
import pytest
from conftest import REVA

from app.services.resume_preview import MAX_RESUME_BYTES, normalize_skill, preview_resume


def resume(text):
    doc = docx.Document()
    doc.add_heading("Skills", 1)
    if text:
        doc.add_paragraph(text)
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def test_local_catalogue_preview():
    catalogue = [SimpleNamespace(id=i, name=name) for i, name in enumerate(("JS", "JavaScript", "SQL", "PostgreSQL", "PyTorch", "C"))]
    result = preview_resume(resume("JS JavaScript Postgres PyTorch C++ synthetic-contact@example.invalid"), "docx", catalogue)
    assert [item["name"] for item in result["skills"]] == ["JavaScript", "PostgreSQL", "PyTorch"]
    assert result["section_line_counts"]["skills"] == 1
    assert "example.invalid" not in str(result)
    assert normalize_skill("PostgreSQL") != normalize_skill("SQL")


@pytest.mark.parametrize(("filename", "data", "status"), [
    ("resume.txt", b"hello", 415), ("resume.pdf", b"bad", 422),
    ("resume.pdf", b"%PDF- broken", 422), ("resume.docx", resume(""), 422),
    ("resume.docx", b"PK\x03\x04" + b"x" * MAX_RESUME_BYTES, 413),
])
def test_rejects_invalid_uploads(client, auth, filename, data, status):
    assert client.post("/api/v1/career/resume/preview", headers=auth(REVA["student"]),
                       files={"file": (filename, data)}).status_code == status


def test_preview_is_private_and_does_not_save(client, auth):
    path = "/api/v1/career/resume/preview"
    headers = auth(REVA["student"])
    file = {"file": ("resume.docx", resume("JavaScript and Python"))}
    before = client.get("/api/v1/career/skills", headers=headers).json()
    result = client.post(path, headers=headers, files=file)
    assert result.status_code == 200 and result.headers["cache-control"] == "private, no-store"
    assert client.get("/api/v1/career/skills", headers=headers).json() == before
    assert client.post(path, headers=auth(REVA["placement"]), files=file).status_code == 403
    assert client.post(path, files=file).status_code == 401


def test_pdf_preview_preserves_page_locator():
    from tests.test_document_provenance import pdf_with_pages

    result = preview_resume(pdf_with_pages(), "pdf", [SimpleNamespace(id=1, name="Meadow")])
    assert result["skills"][0]["page"] == 3
