"""Frozen synthetic ranking smoke test. Run as python -m scripts.benchmark_career_ranking."""
import json
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from types import SimpleNamespace

from app.services.career_ranking import lexical_job_key, rank_jobs
from app.services.career_service import mentions
from app.services.job_requirements import extract_requirements
from app.services.skill_normalization import catalogue_patterns
from scripts.research_evaluation import rank_metrics

SKILLS = ("SQL", "PostgreSQL", "Python", "PyTorch", "Java", "JavaScript", "Docker", "Kubernetes")
POSTINGS = {
    "a": "Required: Java, SQL\nPreferred: Docker",
    "b": "Required: PostgreSQL\nPreferred: Docker",
    "c": "Required: PyTorch, Python",
    "d": "Required: Kubernetes",
    "e": "Required: JavaScript",
    "f": "Required: Java\nPreferred: SQL",
    "g": "Required: SQL\nPreferred: Python",
    "h": "Required: Python\nPreferred: Kubernetes and UnknownTool",
}
PROFILES = [
    ({"SQL": True, "Docker": False}, {"g": 3, "b": 2, "a": 1}),
    ({"Python": True, "PyTorch": False}, {"h": 3, "c": 2, "g": 1}),
    ({"Java": True, "SQL": False}, {"f": 3, "a": 2, "g": 1}),
    ({"Kubernetes": True, "Docker": False}, {"d": 3, "h": 2, "b": 1}),
]


def run():
    catalogue = catalogue_patterns([SimpleNamespace(id=i, name=name) for i, name in enumerate(SKILLS)])
    report = {"fixture": "career-v1", "profiles": len(PROFILES), "postings": len(POSTINGS), "strategies": {}}
    for enabled in (False, True):
        rows, times, checked = [], [], 0
        for profile, labels in PROFILES:
            evidence = {i: SimpleNamespace(is_verified=profile[name]) for i, name in enumerate(SKILLS) if name in profile}
            owned = [(name, "institution_verified" if verified else "student_declared") for name, verified in profile.items()]
            jobs = []
            for job_id, description in POSTINGS.items():
                asked = [skill for skill in SKILLS if mentions(description, skill)]
                matched = [skill for skill in asked if skill in profile]
                jobs.append({"id": job_id, "relevant": True, "title_fit": True, "matched": matched,
                             "match": round(100 * len(matched) / len(asked)),
                             "requirements": extract_requirements(description, catalogue, evidence)})
            baseline = sorted(jobs, key=lexical_job_key)
            first, _ = rank_jobs(baseline, owned, enabled)
            order = [job["id"] for job in first]
            for _ in range(100):
                start = perf_counter()
                ranked, _ = rank_jobs(baseline, owned, enabled)
                times.append((perf_counter() - start) * 1000)
                assert [job["id"] for job in ranked] == order
            for job in first:
                if match := job.get("matching"):
                    signals = match["signals"]
                    assert match["score"] == sum(s["points"] for s in signals) / sum(s["possible_points"] for s in signals)
                    checked += 1
            rows.append(rank_metrics(order[:5], labels) | {"precision_at_5": len(set(order[:5]) & labels.keys()) / 5})
        report["strategies"]["relationships" if enabled else "lexical"] = {
            **{metric: mean(row[metric] for row in rows) for metric in rows[0]},
            "consistent_runs": len(times), "explanations_reconciled": checked,
            "rerank_only_p50_ms": median(times), "rerank_only_p95_ms": sorted(times)[379],
        }
    return report


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[2] / "research/results/career_ranking_v1.json"
    target.write_text(json.dumps(run(), indent=2) + "\n")
    print(target.read_text())
