"""Saathi wellbeing companion (students only). Nothing said here is stored on the server, audited, or shared with
mentors or staff."""
from typing import Any, List, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.profile import Student
from app.models.student_intelligence import StudentSkill
from app.models.user import User
from app.services.wellbeing import EXERCISES, HELPLINES, Saathi

router = APIRouter(prefix="/wellbeing", tags=["Saathi wellbeing companion"])


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=4000)


class ChatIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: List[Turn] = Field(default_factory=list, max_length=16)


def _student(db: Session, user: User) -> Student:
    if user.role != "student":
        raise HTTPException(status_code=403, detail="Saathi is for students.")
    s = db.query(Student).filter(Student.user_id == user.id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Student profile not found")
    return s


def _first(user: User) -> str:
    import re
    return re.sub(r"\s*\[.*?\]", "", user.full_name or "").split(" ")[0]


@router.get("/exercises")
def exercises(user: User = Depends(get_current_active_user), db: Session = Depends(get_db)) -> Any:
    _student(db, user)
    return {"exercises": EXERCISES, "helplines": HELPLINES}


@router.post("/chat")
def chat(body: ChatIn, user: User = Depends(get_current_active_user), db: Session = Depends(get_db)) -> Any:
    s = _student(db, user)
    # Light, encouraging context only: their goal and what they're good at. Never marks or alerts.
    from app.models.student_intelligence import Skill
    strong = [n for (n,) in db.query(Skill.name).join(StudentSkill, StudentSkill.skill_id == Skill.id)
              .filter(StudentSkill.student_id == s.id, StudentSkill.proficiency_level.in_(["Intermediate", "Advanced", "Expert"]))
              .limit(4).all()]
    goal = (s.career_goals or [None])[0] if isinstance(s.career_goals, list) else None
    return Saathi(_first(user), {"career_goal": goal, "strengths": strong}).reply(
        body.message, [t.model_dump() for t in body.history])
