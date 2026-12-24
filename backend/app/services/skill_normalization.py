"""Exact catalogue identity and conservative matching shared by career inputs."""
import re

ALIASES = {
    "javascript": ("JavaScript", "JS", "ECMAScript"),
    "typescript": ("TypeScript", "TS"),
    "postgresql": ("PostgreSQL", "Postgres"),
    "pytorch": ("PyTorch", "Py Torch"),
    "kubernetes": ("Kubernetes", "K8s"),
}

def normalize_skill(name: str) -> str:
    key = " ".join(name.casefold().split())
    return next((canonical for canonical, aliases in ALIASES.items()
                 if key in {alias.casefold() for alias in aliases}), key)


def catalogue_patterns(catalogue):
    patterns = {}
    for skill in sorted(catalogue, key=lambda item: (item.name.strip().casefold() != normalize_skill(item.name), item.id)):
        key = normalize_skill(skill.name)
        if not key or key in patterns:
            continue
        aliases = ALIASES.get(key, (key,))
        alternatives = "|".join(r"\s+".join(map(re.escape, alias.split())) for alias in sorted(aliases, key=lambda a: (-len(a), a)))
        patterns[key] = (skill, re.compile(r"(?<![\w+#.])(?:" + alternatives + r")(?![\w+#]|\.\w)", re.I))
    return patterns
