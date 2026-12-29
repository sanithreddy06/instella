"""Instella Assistant: one chat endpoint for every signed-in user (university staff, students and Instella staff)."""
from typing import Any, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_active_user, get_university_user
from app.core.config import settings
from app.core.database import get_db
from app.models.user import PLATFORM_ROLES, User
from app.services.kamppro_assistant import InstellaAssistant

router = APIRouter(prefix="/assistant", tags=["Instella Assistant"])


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=4000)


class AskIn(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    history: List[Turn] = Field(default_factory=list, max_length=12)


def assistant_user(request: Request, user: User = Depends(get_current_active_user),
                   db: Session = Depends(get_db)) -> User:
    """Instella staff use it as they are; university users pass the same checks as their workspace."""
    if user.role in PLATFORM_ROLES:
        return user
    return get_university_user(request, user, db)


@router.post("/ask")
def ask(body: AskIn, user: User = Depends(assistant_user), db: Session = Depends(get_db)) -> Any:
    return InstellaAssistant(db, user).ask(body.question, [t.model_dump() for t in body.history])


@router.get("/status")
def status(user: User = Depends(assistant_user), db: Session = Depends(get_db)) -> Any:
    """Describe configured capability, not a claim that an external model is reachable."""
    from app.services.general_chat import general_chat_configured
    from app.services.grounded_generation import gemini_configured
    assistant = InstellaAssistant(db, user)
    configured = (settings.LLM_PROVIDER == "openai_compatible" and bool(settings.LLM_API_KEY)
                  if assistant.platform else "ai_assistant" in assistant.modules() and (gemini_configured() or general_chat_configured()))
    return {"llm_configured": configured, "mode": "configured_model" if configured else "local",
            "document_retrieval": not assistant.platform and "ai_assistant" in assistant.modules(),
            "general_chat": bool(not assistant.platform and configured and general_chat_configured())}


@router.get("/suggestions")
def suggestions(user: User = Depends(assistant_user), db: Session = Depends(get_db)) -> Any:
    return InstellaAssistant(db, user).suggestions()


STAFF_ROLES = ("admin", "mentor", "faculty")


@router.get("/student-groups")
def student_groups(group: Literal["slow", "advanced", "backlogs", "attendance"],
                   user: User = Depends(assistant_user), db: Session = Depends(get_db)) -> Any:
    """Use the assistant's scoped calculation without creating an alert or a chat turn."""
    from app.services.academic_rankings import answer
    assistant = InstellaAssistant(db, user)
    if user.role not in STAFF_ROLES or "risk_identification" not in assistant.modules():
        raise HTTPException(403, "Early alerts are unavailable for this account.")
    questions = {
        "slow": "list all slow learners",
        "advanced": "list all advanced learners",
        "backlogs": "students with more than 5 backlogs",
        "attendance": "students with attendance below 75%",
    }
    result = answer(assistant, questions[group], [])
    if not result or "items" not in result:
        raise HTTPException(403, "Academic records are unavailable for this account.")
    return result


class PrepIn(BaseModel):
    student_id: int


@router.get("/priorities")
def priorities(user: User = Depends(assistant_user), db: Session = Depends(get_db)) -> Any:
    """AI-ranked list of the caller's students who need attention, with one suggested next step each."""
    if user.role not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Priorities are for mentors, faculty and administrators.")
    return InstellaAssistant(db, user).priorities()


@router.post("/prep")
def prep(body: PrepIn, user: User = Depends(assistant_user), db: Session = Depends(get_db)) -> Any:
    """Meeting prep for one of the caller's students: summary, talking points and a draft message."""
    if user.role not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Meeting prep is for mentors, faculty and administrators.")
    out = InstellaAssistant(db, user).prep(body.student_id)
    if out is None:
        raise HTTPException(status_code=404, detail="Student not found")
    return out


@router.get("/attendance-plan")
def attendance_plan(student_id: Optional[int] = None, remaining: int = Query(15, ge=1, le=60),
                    user: User = Depends(assistant_user), db: Session = Depends(get_db)) -> Any:
    """Attendance Recovery Planner. Students get their own plan; staff pass a student they can see."""
    from app.services.attendance_planner import own_student_id, plan
    if user.role in PLATFORM_ROLES:
        raise HTTPException(status_code=403, detail="Attendance plans are inside each university's workspace.")
    sid = own_student_id(db, user) if user.role == "student" else student_id
    if not sid:
        raise HTTPException(status_code=422, detail="Choose a student.")
    out = plan(db, sid, remaining)
    if out is None:
        raise HTTPException(status_code=404, detail="Student not found")
    return out
