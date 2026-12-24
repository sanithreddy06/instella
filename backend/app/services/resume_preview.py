"""Local, non-persistent resume review using the tenant skill catalogue."""
from app.services.document_text import extract_sections
from app.services.skill_normalization import catalogue_patterns
from app.services.skill_normalization import normalize_skill as normalize_skill

MAX_RESUME_BYTES = 2 * 1024 * 1024
SECTION_NAMES = {
    "education": "education", "academic background": "education",
    "skills": "skills", "technical skills": "skills", "technologies": "skills",
    "projects": "projects", "personal projects": "projects",
    "experience": "experience", "work experience": "experience", "professional experience": "experience",
    "certifications": "certifications", "certificates": "certifications",
}


def preview_resume(data: bytes, extension: str, catalogue) -> dict:
    sections = extract_sections(data, extension)
    if sum(len(section["text"]) for section in sections) > 80_000:
        raise ValueError("Resume text exceeds the review limit.")
    skills = catalogue_patterns(catalogue)
    found = {}
    counts = dict.fromkeys(dict.fromkeys(SECTION_NAMES.values()), 0)
    for section in sections:
        category = SECTION_NAMES.get(section["section"].strip().rstrip(":").casefold())
        for line in section["text"].splitlines():
            line = line.strip()
            if not line:
                continue
            heading = SECTION_NAMES.get(line.rstrip(":").casefold())
            if heading:
                category = heading
                continue
            if category:
                counts[category] += 1
            for key, (skill, pattern) in skills.items():
                if key not in found and pattern.search(line):
                    found[key] = {
                        "skill_id": skill.id, "name": skill.name, "provenance": "resume_preview",
                        "page": section["page_number"], "section": category,
                    }
    return {"skills": sorted(found.values(), key=lambda item: item["name"].casefold()), "section_line_counts": counts}
