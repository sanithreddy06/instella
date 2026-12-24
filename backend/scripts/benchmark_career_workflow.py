"""Offline career workflow evaluation. Run with python -m scripts.benchmark_career_workflow."""
import hashlib
import json
import platform
from io import BytesIO
from math import ceil
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from types import SimpleNamespace

from docx import Document

from app.services.career_ranking import lexical_job_key, rank_jobs
from app.services.career_roadmap import build_roadmap
from app.services.career_service import mentions
from app.services.job_requirements import extract_requirements
from app.services.resume_preview import preview_resume
from app.services.skill_normalization import catalogue_patterns
from scripts.benchmark_career_ranking import POSTINGS, PROFILES, SKILLS
from scripts.research_evaluation import rank_metrics

RESUMES = [
    ("JS, Java, and Postgres. Built a dashboard.", ["JavaScript", "Java", "PostgreSQL"]),
    ("Python, PyTorch and Docker; evaluated a classifier.", ["Python", "PyTorch", "Docker"]),
    ("SQL and Kubernetes; prepared deployment checks.", ["SQL", "Kubernetes"]),
    ("Presented a workshop on documentation.", []),
]
REQUIREMENTS = {
    "a": (["Java", "SQL"], ["Docker"], []),
    "b": (["PostgreSQL"], ["Docker"], []),
    "c": (["PyTorch", "Python"], [], []),
    "d": (["Kubernetes"], [], []),
    "e": (["JavaScript"], [], []),
    "f": (["Java"], ["SQL"], []),
    "g": (["SQL"], ["Python"], []),
    "h": (["Python"], ["Kubernetes"], [("preferred", "UnknownTool")]),
}
# Each entry labels the expected ordered objectives for postings a through h.
GAPS = [
    [["Java"], ["PostgreSQL"], ["PyTorch", "Python"], ["Kubernetes"], ["JavaScript"], ["Java"], ["Python"], ["Python", "Kubernetes"]],
    [["Java", "SQL", "Docker"], ["PostgreSQL", "Docker"], [], ["Kubernetes"], ["JavaScript"], ["Java", "SQL"], ["SQL"], ["Kubernetes"]],
    [["Docker"], ["PostgreSQL", "Docker"], ["PyTorch", "Python"], ["Kubernetes"], ["JavaScript"], [], ["Python"], ["Python", "Kubernetes"]],
    [["Java", "SQL"], ["PostgreSQL"], ["PyTorch", "Python"], [], ["JavaScript"], ["Java", "SQL"], ["SQL", "Python"], ["Python"]],
]


def docx_bytes(text):
    doc = Document()
    doc.add_heading("Skills", level=1)
    doc.add_paragraph(text)
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def latency(samples):
    return {"samples": len(samples), "p50_ms": median(samples), "p95_ms": sorted(samples)[ceil(0.95 * len(samples)) - 1]}


def valid_explanation(job, profile):
    match = job["matching"]
    expected = [(group, name) for group, names in zip(("required", "preferred"), REQUIREMENTS[job["id"]][:2], strict=True)
                for name in names]
    signals = match["signals"]
    if set(expected) != {(signal["group"], signal["skill"]) for signal in signals} or len(expected) != len(signals):
        return False
    for signal in signals:
        skill = signal["skill"]
        evidence_source = skill if signal["signal"] == "exact" else signal["related_skill"]
        if signal["signal"] == "related" and (evidence_source == skill or skill in profile or evidence_source not in profile):
            return False
        if signal["signal"] != "related" and signal["signal"] != ("exact" if skill in profile else "missing"):
            return False
        expected_evidence = ("institution_verified" if profile[evidence_source] else "student_declared") if evidence_source in profile else None
        if signal["evidence"] != expected_evidence:
            return False
        weight = 2 if signal["group"] == "required" else 1
        factor = {"exact": 1, "related": 0.25, "missing": 0}[signal["signal"]]
        if signal["possible_points"] != weight or signal["points"] != weight * factor * (1 if profile.get(evidence_source) else 0.5):
            return False
    return match["score"] == sum(row["points"] for row in signals) / sum(row["possible_points"] for row in signals)


def run(repeats=100):
    catalogue = [SimpleNamespace(id=i, name=name) for i, name in enumerate(SKILLS)]
    patterns = catalogue_patterns(catalogue)
    payload = (SKILLS, POSTINGS, PROFILES, RESUMES, REQUIREMENTS, GAPS)
    report = {"fixture": "career-workflow-v1", "sha256": hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
              "environment": {"python": platform.python_version(), "system": platform.system(), "machine": platform.machine()}}
    true_positive = found = expected = 0
    preview_times = []
    for content, labels in RESUMES:
        data = docx_bytes(content)
        for _ in range(repeats):
            start = perf_counter()
            observed = {item["name"] for item in preview_resume(data, "docx", catalogue)["skills"]}
            preview_times.append((perf_counter() - start) * 1000)
        true_positive += len(observed.intersection(labels))
        found += len(observed)
        expected += len(labels)
    report["resume"] = {"precision": true_positive / found, "recall": true_positive / expected,
                        "true_positives": true_positive, "predicted": found, "expected": expected, **latency(preview_times)}

    plans_ok = classifications_ok = 0
    requirement_times, roadmap_times = [], []
    rows = {False: [], True: []}
    timings = {False: [], True: []}
    stable = dict.fromkeys(rows, 0)
    valid = explained = 0
    for (profile, labels), gaps in zip(PROFILES, GAPS, strict=True):
        evidence = {skill.id: SimpleNamespace(is_verified=profile[skill.name]) for skill in catalogue if skill.name in profile}
        owned = [(name, "institution_verified" if verified else "student_declared") for name, verified in profile.items()]
        jobs = []
        for (job_id, description), expected_gaps in zip(POSTINGS.items(), gaps, strict=True):
            for _ in range(repeats):
                start = perf_counter()
                req = extract_requirements(description, patterns, evidence)
                requirement_times.append((perf_counter() - start) * 1000)
                start = perf_counter()
                plan = build_roadmap(req, owned, [], {})
                roadmap_times.append((perf_counter() - start) * 1000)
            required, preferred, unknown = REQUIREMENTS[job_id]
            classifications_ok += (
                {item["name"] for item in req["required"]} == set(required)
                and {item["name"] for item in req["preferred"]} == set(preferred)
                and [(item["classification"], item["text"]) for item in req["unknown"]] == unknown
            )
            expected_sequence = [("required" if name in required else "preferred", name) for name in expected_gaps]
            plans_ok += [(item["group"], item["skill"]) for item in plan["objectives"]] == expected_sequence
            asked = [skill for skill in SKILLS if mentions(description, skill)]
            matched = [skill for skill in asked if skill in profile]
            jobs.append({"id": job_id, "relevant": True, "title_fit": True, "matched": matched,
                         "match": round(100 * len(matched) / len(asked)), "requirements": req})

        for enabled in rows:
            for trial in range(repeats):
                start = perf_counter()
                ranked, _ = rank_jobs(sorted(jobs, key=lexical_job_key), owned, enabled)
                timings[enabled].append((perf_counter() - start) * 1000)
                if trial == 0:
                    reference = ranked
                stable[enabled] += ranked == reference
            top = [job["id"] for job in reference[:5]]
            rows[enabled].append(rank_metrics(top, labels) | {"precision_at_5": len(set(top) & labels.keys()) / 5})
            for job in reference:
                if "matching" in job:
                    explained += 1
                    valid += valid_explanation(job, profile)
    total = len(PROFILES) * len(POSTINGS)
    report["requirements"] = {"exact_cases": classifications_ok, "cases": total, **latency(requirement_times)}
    report["roadmap"] = {"correct_priority_cases": plans_ok, "cases": total, **latency(roadmap_times)}
    report["explanations"] = {"valid": valid, "evaluated": explained}
    report["ranking"] = {
        name: {**{key: mean(row[key] for row in rows[enabled]) for key in rows[enabled][0]},
               "consistent_runs": stable[enabled], **latency(timings[enabled])}
        for enabled, name in ((False, "lexical"), (True, "relationships"))
    }
    return report


if __name__ == "__main__":
    result = json.dumps(run(), indent=2) + "\n"
    target = Path(__file__).resolve().parents[2] / "research/results/career_workflow_v1.json"
    target.write_text(result)
    print(result, end="")
