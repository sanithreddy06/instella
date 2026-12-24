"""Career readiness for students: choose career paths, declare skills, see live jobs and an AI coach.

Students act on their own record. Staff (admin, mentor, faculty, placement officer) can read a student they are
allowed to see by passing ``student_id``; only the student changes their own choices.
"""
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy.orm import Session

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.profile import Student
from app.models.student_intelligence import Skill
from app.models.user import User
from app.services.career_service import CareerService
from app.services.resume_preview import MAX_RESUME_BYTES, preview_resume

router = APIRouter(prefix="/career", tags=["Career Readiness"])


def _student(db: Session, user: User, student_id: Optional[int], write: bool = False) -> Student:
    if user.role == "student":
        s = db.query(Student).filter(Student.user_id == user.id).first()
    else:
        if write:
            raise HTTPException(status_code=403, detail="Only the student can change their own career choices.")
        s = db.query(Student).filter(Student.id == student_id).first() if student_id else None
    if not s:
        raise HTTPException(status_code=404, detail="Student not found")
    return s


class GoalsIn(BaseModel):
    role_ids: List[int] = Field(..., min_length=1, max_length=3)


class SkillLevel(BaseModel):
    skill_id: int
    level: Optional[str] = None  # None removes a self-reported skill


class SkillsIn(BaseModel):
    items: List[SkillLevel] = Field(..., max_length=80)


@router.get("/options")
def options(student_id: Optional[int] = None, db: Session = Depends(get_db), user: User = Depends(get_current_active_user)) -> Any:
    return CareerService(db, _student(db, user, student_id)).options()


@router.put("/goals")
def set_goals(body: GoalsIn, db: Session = Depends(get_db), user: User = Depends(get_current_active_user)) -> Any:
    return CareerService(db, _student(db, user, None, write=True)).set_goals(body.role_ids)


@router.get("/skills")
def skills(role_id: Optional[int] = None, student_id: Optional[int] = None, db: Session = Depends(get_db),
           user: User = Depends(get_current_active_user)) -> Any:
    svc = CareerService(db, _student(db, user, student_id))
    role = svc.role(role_id)
    return {"role": {"id": role.id, "title": role.title}, "skills": svc.role_skills(role)}


@router.put("/skills")
def save_skills(body: SkillsIn, db: Session = Depends(get_db), user: User = Depends(get_current_active_user)) -> Any:
    svc = CareerService(db, _student(db, user, None, write=True))
    svc.save_skills([i.model_dump() for i in body.items])
    return {"saved": len(body.items)}


@router.get("/jobs")
def jobs(role_id: Optional[int] = None, student_id: Optional[int] = None, where: Optional[str] = Query(None, max_length=60),
         db: Session = Depends(get_db), user: User = Depends(get_current_active_user)) -> Any:
    svc = CareerService(db, _student(db, user, student_id))
    return svc.jobs(svc.role(role_id), where)


@router.get("/coach")
def coach(response: Response, role_id: Optional[int] = None, student_id: Optional[int] = None,
          where: Optional[str] = Query(None, max_length=60), db: Session = Depends(get_db),
          user: User = Depends(get_current_active_user)) -> Any:
    svc = CareerService(db, _student(db, user, student_id))
    response.headers["Cache-Control"] = "private, no-store"
    return svc.coach(svc.role(role_id), where) | {
        "external_provider": svc.coach_provider_origin() if user.role == "student" else None,
    }


class CoachApproval(BaseModel):
    role_id: int
    where: Optional[str] = Field(None, max_length=60)
    approve_external: StrictBool
    provider_origin: str = Field(max_length=300)


@router.post("/coach")
def approved_coach(body: CoachApproval, response: Response, db: Session = Depends(get_db),
                   user: User = Depends(get_current_active_user)) -> Any:
    svc = CareerService(db, _student(db, user, None, write=True))
    response.headers["Cache-Control"] = "private, no-store"
    origin = body.provider_origin if body.approve_external else None
    return svc.coach(svc.role(body.role_id), body.where, approved_provider=origin)


@router.get("/coach/roadmap")
def roadmap(
    response: Response,
    role_id: Optional[int] = None,
    student_id: Optional[int] = None,
    where: Optional[str] = Query(None, max_length=60),
    job_id: Optional[str] = Query(None, min_length=1, max_length=160),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_active_user),
) -> Any:
    svc = CareerService(db, _student(db, user, student_id))
    plan = svc.roadmap(svc.role(role_id), where, job_id)
    response.headers["Cache-Control"] = "private, no-store"
    return plan


@router.post("/resume/preview")
def resume_preview(
    response: Response, file: UploadFile = File(...), db: Session = Depends(get_db),
    user: User = Depends(get_current_active_user),
) -> Any:
    """Review skill mentions locally before choosing what to declare through /career/skills."""
    _student(db, user, None, write=True)
    response.headers["Cache-Control"] = "private, no-store"
    extension = (file.filename or "").rsplit(".", 1)[-1].lower()
    signatures = {"pdf": b"%PDF-", "docx": b"PK\x03\x04"}
    if extension not in signatures:
        raise HTTPException(status_code=415, detail="Use a PDF or DOCX resume.")
    data = file.file.read(MAX_RESUME_BYTES + 1)
    if len(data) > MAX_RESUME_BYTES:
        raise HTTPException(status_code=413, detail="Resume exceeds 2 MiB.")
    if not data.startswith(signatures[extension]):
        raise HTTPException(status_code=422, detail="Resume content does not match its file type.")
    catalogue = db.query(Skill).filter(Skill.university_id == user.university_id).all()
    try:
        return preview_resume(data, extension, catalogue)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Resume could not be read or contains no extractable text.") from exc
