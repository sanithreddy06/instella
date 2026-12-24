"""Local, non-persistent resume review using the tenant skill catalogue."""
import re

from app.services.document_text import extract_sections

MAX_RESUME_BYTES = 2 * 1024 * 1024
ALIASES = {
    "javascript": ("JavaScript", "JS", "ECMAScript"),
    "typescript": ("TypeScript", "TS"),
    "postgresql": ("PostgreSQL", "Postgres"),
    "pytorch": ("PyTorch", "Py Torch"),
    "kubernetes": ("Kubernetes", "K8s"),
}
SECTION_NAMES = {
    "education": "education", "academic background": "education",
    "skills": "skills", "technical skills": "skills", "technologies": "skills",
    "projects": "projects", "personal projects": "projects",
    "experience": "experience", "work experience": "experience", "professional experience": "experience",
    "certifications": "certifications", "certificates": "certifications",
}


def normalize_skill(name: str) -> str:
    key = " ".join(name.casefold().split())
    return next((canonical for canonical, aliases in ALIASES.items()
                 if key in {alias.casefold() for alias in aliases}), key)


def _skill_pattern(name: str):
    aliases = ALIASES.get(normalize_skill(name), (name,))
    return re.compile(r"(?<![\w+#])(?:" + "|".join(map(re.escape, aliases)) + r")(?![\w+#])", re.I)


def preview_resume(data: bytes, extension: str, catalogue) -> dict:
    sections = extract_sections(data, extension)
    if sum(len(section["text"]) for section in sections) > 80_000:
        raise ValueError("Resume text exceeds the review limit.")
    # Prefer the canonical catalogue entry when aliases are represented twice.
    skills = {}
    for skill in sorted(catalogue, key=lambda skill: (skill.name.casefold() != normalize_skill(skill.name), skill.id)):
        skills.setdefault(normalize_skill(skill.name), (skill, _skill_pattern(skill.name)))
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
