"""Local requirement scoring. Related skills never satisfy an exact requirement."""
import math

from app.services.skill_normalization import normalize_skill

RELATED = {
    frozenset(pair) for pair in (
        ("javascript", "typescript"), ("sql", "postgresql"), ("python", "pytorch"),
        ("docker", "kubernetes"), ("java", "kotlin"),
    )
}
EVIDENCE_WEIGHT = {"institution_verified": 1.0, "student_declared": 0.5}


def lexical_job_key(job):
    return not job["relevant"], not job["title_fit"], -len(job["matched"]), -(job["match"] or 0)


def explain_match(requirements, owned):
    signals = []
    for group, weight in (("required", 2), ("preferred", 1)):
        for requirement in requirements[group]:
            key = normalize_skill(requirement["name"])
            evidence = requirement["evidence"]
            signal, related, factor = "missing", None, 0
            if evidence in EVIDENCE_WEIGHT:
                signal, factor = "exact", EVIDENCE_WEIGHT[evidence]
            else:
                neighbors = [(name, state) for name, state in owned
                             if frozenset((key, normalize_skill(name))) in RELATED and state in EVIDENCE_WEIGHT]
                if neighbors:
                    related, evidence = min(neighbors, key=lambda item: (-EVIDENCE_WEIGHT[item[1]], item[0]))
                    signal, factor = "related", 0.25 * EVIDENCE_WEIGHT[evidence]
            signals.append({
                "skill": requirement["name"], "group": group, "signal": signal, "evidence": evidence,
                "related_skill": related, "points": weight * factor, "possible_points": weight,
            })
    total = sum(signal["possible_points"] for signal in signals)
    return {"score": sum(signal["points"] for signal in signals) / total if total else None, "signals": signals}


def rank_jobs(jobs, owned, enabled, scorer=explain_match):
    """Reorder eligible jobs only, keeping lexical ties and unknown-only slots."""
    if not enabled or not owned:
        return jobs, "lexical"
    try:
        scored = []
        for index, job in enumerate(jobs):
            result = scorer(job["requirements"], owned)
            score = result["score"]
            if score is None:
                continue
            if not isinstance(score, (int, float)) or not math.isfinite(score) or not 0 <= score <= 1:
                return jobs, "lexical"
            scored.append((index, job | {"matching": result}))
        if not scored or not any(job["matching"]["score"] for _, job in scored):
            return jobs, "lexical"
        ranked = list(jobs)
        ordered = sorted(scored, key=lambda item: -item[1]["matching"]["score"])
        for (index, _), (_, job) in zip(scored, ordered, strict=True):
            ranked[index] = job
        return ranked, "skill_relationships"
    except Exception:  # noqa: BLE001 — an optional ranking signal must not break the existing feed
        return jobs, "lexical"
