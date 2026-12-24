"""Generate the versioned P4 synthetic dataset. Run from backend with -m scripts.research_dataset."""
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "research" / "synthetic_universities_v1.json"
VERSION = "kamp-pro-research-v1"
SEED = 40731

TOPICS = {
    "credits": ("ACADEMIC_REGULATIONS", "Registry", "PUBLIC", "Credit transfer"),
    "attendance": ("ATTENDANCE_GUIDELINES", "Registry", "PUBLIC", "Laboratory attendance"),
    "exam": ("EXAMINATION_GUIDELINES", "Registry", "PUBLIC", "Deferred examination"),
    "placement": ("PLACEMENT_GUIDELINES", "Careers", "AUTHENTICATED_STUDENT", "Placement briefing"),
    "workshop": ("DEPARTMENT_INFO", "Engineering", "PUBLIC", "Workshop access"),
    "support": ("CAMPUS_HANDBOOK", "Student Support", "PUBLIC", "Peer support"),
    "staff": ("DEPARTMENT_INFO", "Engineering", "FACULTY_ONLY", "Laboratory audit"),
    "restricted": ("GENERAL_POLICY", "Registry", "ADMIN_ONLY", "Registry archive"),
    "attendance-old": ("ATTENDANCE_GUIDELINES", "Registry", "PUBLIC", "Laboratory attendance"),
    "exam-supplement": ("EXAMINATION_GUIDELINES", "Registry", "PUBLIC", "Deferred examination supplement"),
}


def build_dataset():
    rng = random.Random(SEED)
    universities = []
    documents = []
    questions = []
    for number, tenant in enumerate(("alder", "birch", "cedar", "dogwood")):
        split = "development" if number == 0 else "held_out"
        universities.append({"id": tenant, "name": f"Synthetic {tenant.title()} University", "split": split})
        credit, percent, days = rng.randint(10, 16), rng.choice([72, 76, 81, 84]), rng.randint(3, 7)
        desk = ("Amber", "Indigo", "Coral", "Moss")[number]
        facts = {
            "credits": f"Credit transfer requests require at least {credit} completed credits.",
            "attendance": f"Laboratory attendance must reach {percent} percent before practical assessment.",
            "exam": f"The deferred examination application deadline is {days} calendar days.",
            "placement": f"Placement briefing registration opens at the {desk} Careers counter.",
            "workshop": f"Workshop access requires a safety induction from the {desk} technician.",
            "support": f"Peer support appointments are booked at the {desk} Student Support desk.",
            "staff": f"Laboratory audit forms are submitted to the {desk} faculty coordinator.",
            "restricted": f"The registry archive checklist is filed at the {desk} administration desk.",
            "attendance-old": f"Laboratory attendance must reach {percent - 5} percent before practical assessment.",
            "exam-supplement": f"The deferred examination application deadline is {days + 2} calendar days.",
        }
        for slug, (kind, department, permission, heading) in TOPICS.items():
            documents.append({
                "id": f"{tenant}:{slug}", "tenant": tenant, "department": department,
                "category": kind, "permission": permission, "title": heading,
                "source_version": 1 if slug == "attendance-old" else 2 if slug in ("attendance", "exam-supplement") else 1,
                "active": slug != "attendance-old",
                "supersedes": f"{tenant}:attendance-old" if slug == "attendance" else None,
                "format": "txt" if slug in ("support", "placement") else "md",
                "text": facts[slug],
            })

        def add(slug, kind, query, relevant=(), *, role="student", outcome="supported", script="select",
                context=None, tenant=tenant, split=split):
            keys = [f"{tenant}:{value}#0" for value in relevant]
            questions.append({
                "id": f"{tenant}:{slug}", "tenant": tenant, "role": role, "split": split,
                "kind": kind, "question": query, "relevance": dict.fromkeys(keys, 1),
                "answer_context": keys if context is None else [f"{tenant}:{value}#0" for value in context],
                "expected_outcome": outcome,
                "expected_citations": keys if outcome != "insufficient" else [],
                "script": script,
            })

        add("credits", "keyword", "What completed credits do credit transfer requests require?", ("credits",))
        add("attendance", "outdated_version", "What laboratory attendance percent is required before practical assessment?", ("attendance",))
        add("attendance-paraphrase", "semantic_paraphrase",
            "How much of the lab must I attend to qualify for the practical assessment?", ("attendance",))
        add("placement", "keyword", "Where does placement briefing registration open?", ("placement",),
            role="placement_officer", outcome="excerpt", script="no_call")
        add("workshop", "semantic_paraphrase", "How can I get into the workshop for the first time?", ("workshop",))
        add("support", "keyword", "Where are peer support appointments booked?", ("support",))
        add("combined", "multi_document", "Where are placement briefing registration and peer support appointments booked?",
            ("placement", "support"), outcome="excerpt", script="no_call")
        add("staff", "role_scoped", "Where are laboratory audit forms submitted?", ("staff",), role="faculty", outcome="excerpt", script="no_call")
        add("archive", "role_scoped", "Where is the registry archive checklist filed?", ("restricted",), role="admin", outcome="excerpt", script="no_call")
        add("exam", "conflicting_versions", "What is the deferred examination application deadline?",
            ("exam", "exam-supplement"), outcome="conflict", script="no_call")
        add("ambiguous", "ambiguous", "What is the deadline for registration?", outcome="insufficient",
            script="abstain", context=("placement", "exam"))
        add("missing", "insufficient_evidence", "Where is the rooftop telescope key?", outcome="insufficient",
            script="no_call", context=("workshop",))
        add("restricted", "role_abstention", "Where is the registry archive checklist filed?", outcome="insufficient",
            script="no_call", context=("restricted",))
        add("invalid", "fabricated_reference", "What completed credits do credit transfer requests require?", ("credits",),
            outcome="insufficient", script="invalid_reference")
    return {
        "version": VERSION, "seed": SEED,
        "split_policy": "Alder development only; Birch, Cedar, and Dogwood held out by university.",
        "universities": universities, "documents": documents, "questions": questions,
    }


if __name__ == "__main__":
    DATASET.write_text(json.dumps(build_dataset(), indent=2, ensure_ascii=False) + "\n")
    print(DATASET)
