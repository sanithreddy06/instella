"""Deterministic learning objectives for explicit career requirements."""
from urllib.parse import urlsplit

from app.services.career_ranking import explain_match
from app.services.skill_normalization import normalize_skill


def catalogue_resources(entries):
    resources = {}
    for entry in entries:
        if not entry.required_skill or entry.eligibility_conditions or not entry.resource_url:
            continue
        try:
            url = urlsplit(entry.resource_url)
            if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
                continue
        except ValueError:
            continue
        key = normalize_skill(entry.required_skill)
        resources.setdefault(key, {"title": entry.title, "url": entry.resource_url})
    return resources


def build_roadmap(requirements, owned, role_skills, resources):
    role_by_id = {item["skill_id"]: item for item in role_skills}
    signals = explain_match(requirements, owned)["signals"]
    skills, objectives = [], []
    ordered = [(group, item) for group in ("required", "preferred") for item in requirements[group]]
    for (group, requirement), signal in zip(ordered, signals, strict=True):
        name = requirement["name"]
        role_skill = role_by_id.get(requirement["skill_id"])
        # A role target is only applied to the role roadmap, never inferred for a posting.
        level_gap = bool(role_skill and signal["signal"] == "exact" and not role_skill["meets"])
        skills.append({
            **signal, "skill_id": requirement["skill_id"], "level_gap": level_gap,
            "target_level": role_skill["required"] if role_skill else None,
        })
        if signal["signal"] == "exact" and not level_gap:
            continue
        need = "an essential requirement" if group == "required" else "a preferred competency"
        reason = f"{name} is {need} for this target."
        if signal["related_skill"]:
            reason += f" Build on {signal['related_skill']} while practicing {name} directly."
        if level_gap:
            reason += f" The recorded level is below the {role_skill['required']} role target."
        resource = resources.get(normalize_skill(name))
        objectives.append({
            "skill": name, "group": group, "reason": reason,
            "exercise": f"Create a small role-relevant work sample using {name}. Document the inputs and your approach.",
            "completion_criteria": [
                "Define two observable acceptance checks before starting and record the result of each.",
                f"Explain one decision you made using {name} and identify one limitation of the work sample.",
            ],
            "resources": [resource] if resource else [],
        })
    return {"skills": skills, "objectives": objectives, "unknown": requirements["unknown"]}
