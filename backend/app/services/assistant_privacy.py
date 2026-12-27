"""Keep account references and pasted academic records out of external requests."""

import re

from sqlalchemy import func, literal

from app.models.user import User

PRIVATE = re.compile(
    r"\b(?:usn|srn|gpa|cgpa|sgpa|roll number|student id|transcript|grade sheet|scored|obtained)\b"
    r"|\b(?=\w*[^\W\d_])(?=\w*\d\d)\w+\b|\b\d+[a-z]+\d+\w*\b"
    r"|\b(?:marks?|grades?|scores?|attendance)\s*(?:is|of|=|:)?\s*\d"
    r"|\b\d+(?:\.\d+)?\s*(?:marks?|grades?|points? out of)\b",
    re.I,
)


def private_prompt(db, user, text):
    if PRIVATE.search(text):
        return True
    # Compare inside the tenant. Do not fetch a roster or expose matches in the response.
    normalized = " ".join(re.findall(r"\w+", text.lower()))
    if not normalized:
        return False
    return (
        db.query(User.id)
        .filter(
            User.university_id == user.university_id,
            User.role == "student",
            func.lower(User.full_name) != "",
            literal(f" {normalized} ").like("% " + func.lower(User.full_name) + " %"),
        )
        .first()
        is not None
    )
