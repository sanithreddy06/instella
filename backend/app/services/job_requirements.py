"""Extract explicit job requirements without changing the legacy job ranker."""
import re
from html import unescape

_HEADING = re.compile(
    r"^(?P<kind>required(?: skills| qualifications)?|minimum qualifications|requirements|must[- ]haves?"
    r"|preferred(?: skills| qualifications)?|desirable(?: skills)?|nice[- ]to[- ]haves?|bonus(?: skills)?)"
    r"(?:\s*:\s*(?P<body>.*)|\s*)$", re.I,
)
_OTHER_HEADING = re.compile(r"^(?:responsibilities|benefits|about us|about the role|what we offer|how to apply)\s*:?.*$", re.I)
_PREFIX = re.compile(r"^(?P<kind>you must (?:know|have)|must have|required|preferred|desirable)\s+([^:]+)$", re.I)
_SUFFIX = re.compile(r"^(.+?)\s+(?:(?:is|are)\s+)?(required|preferred|desirable|a plus)$", re.I)


def description_text(html: str) -> str:
    lines = re.sub(r"<(?:br\b[^>]*|/?(?:p|li|ul|ol|h[1-6]|div)\b[^>]*)>", "\n", html or "", flags=re.I)
    return unescape(re.sub(r"<[^>]+>", "", lines)).replace("\xa0", " ")[:6000]


def _kind(label: str) -> str:
    return "preferred" if label.lower().startswith(("preferred", "desirable", "nice", "bonus", "a plus")) else "required"


def extract_requirements(description: str, catalogue, student_skills: dict) -> dict:
    classified = {"required": {}, "preferred": {}}
    unknown = {}
    section = None
    for line in re.split(r"\n|;|(?<=[.!?])\s+", description):
        line = line.strip(" \t•*-").rstrip(".").strip()
        if not line:
            continue
        if heading := _HEADING.fullmatch(line):
            section = _kind(heading["kind"])
            line = heading["body"] or ""
        elif _OTHER_HEADING.match(line) or re.fullmatch(r"[\w /&-]+:", line):
            section = None
            continue
        kind, phrase = section, line
        if prefix := _PREFIX.fullmatch(phrase):
            kind, phrase = _kind(prefix[1]), prefix[2]
        elif section is None and (suffix := _SUFFIX.fullmatch(phrase)):
            # With a section heading, a trailing qualifier applies only to its own listed item.
            kind, phrase = _kind(suffix[2]), suffix[1]
        fragments = [phrase] if re.search(r"\b(?:or|not|without|no)\b", phrase, re.I) else re.split(
            r",|\band\b", phrase, flags=re.I,
        )
        line_kind = kind
        for fragment in fragments:
            phrase = fragment.strip()
            kind = line_kind
            if prefix := _PREFIX.fullmatch(phrase):
                kind, phrase = _kind(prefix[1]), prefix[2]
            elif suffix := _SUFFIX.fullmatch(phrase):
                kind, phrase = _kind(suffix[2]), suffix[1]
            if not phrase:
                continue
            # Alternatives and negations are retained verbatim for review.
            matches = [] if re.search(r"\b(?:or|not|without|no)\b", phrase, re.I) else [
                skill for skill, pattern in catalogue.values() if pattern.search(phrase)
            ]
            for skill in matches if kind else []:
                evidence = student_skills.get(skill.id)
                classified[kind][skill.id] = {
                    "skill_id": skill.id, "name": skill.name,
                    "evidence": ("institution_verified" if evidence.is_verified else "student_declared") if evidence else None,
                }
            if not matches or not kind:
                unknown.setdefault((kind, phrase.casefold()), {"text": phrase, "classification": kind or "unspecified"})
    return {
        "required": list(classified["required"].values()),
        "preferred": [item for sid, item in classified["preferred"].items() if sid not in classified["required"]],
        "unknown": list(unknown.values()),
    }
