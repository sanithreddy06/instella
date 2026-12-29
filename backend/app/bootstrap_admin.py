"""Invite the first platform administrator on an empty production database."""
import os

from email_validator import validate_email
from sqlalchemy import text

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.tenancy import TenantScope, set_session_scope
from app.models import EmployeeProfile, Role, User
from app.services.invitation_service import InvitationService

ROLES = {
    "platform_admin": "Instella Super Administrator",
    "platform_employee": "Instella Employee",
    "student": "Student",
    "faculty": "Faculty",
    "mentor": "Mentor",
    "admin": "University Administrator",
    "placement_officer": "Placement Officer",
}


def bootstrap(email: str, name: str) -> None:
    if not settings.is_production or not settings.DATABASE_URL.startswith("postgresql+psycopg://"):
        raise RuntimeError("First administrator setup requires production PostgreSQL.")
    address = validate_email(email, check_deliverability=False).normalized
    with SessionLocal.begin() as db:
        set_session_scope(db, TenantScope(bypass=True))
        db.execute(text("SELECT pg_advisory_xact_lock(478921067)"))
        if db.query(User).first():
            return
        for role, label in ROLES.items():
            if not db.query(Role).filter_by(name=role).first():
                db.add(Role(name=role, display_name=label, permissions=[]))
        db.flush()
        user, _, _ = InvitationService(db).create_user_with_invitation(
            email=address, full_name=name, role="platform_admin", university=None, invited_by=None
        )
        db.add(EmployeeProfile(user_id=user.id, employee_code="ACD-0001"))


if __name__ == "__main__":
    bootstrap(os.environ["INITIAL_ADMIN_EMAIL"], os.getenv("INITIAL_ADMIN_NAME") or "Platform Administrator")
