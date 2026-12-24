"""Prepare the phase-1 demo accounts: Gmail addresses and one shared password.

* Moves the KampPro staff accounts and the three REVA demo accounts to @gmail.com addresses.
* Gives the four sign-in-page accounts the shared password KampPro@2026.

The other seeded accounts keep their addresses and passwords (the test suite seeds its own database and is not
affected). Safe to run more than once. Re-run it after re-seeding. Run from the repository root:

    python database/seeds/set_demo_password.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import get_password_hash, validate_password_strength  # noqa: E402
from app.core.tenancy import tenant_context  # noqa: E402
from app.models.platform import Invitation  # noqa: E402
from app.models.user import User  # noqa: E402

DEMO_PASSWORD = "KampPro@2026"

# old seeded address -> demo address
EMAILS = {
    "superadmin@acedra.example": "kamppro.superadmin@gmail.com",
    "arjun.rao@acedra.example": "arjun.rao.kamppro@gmail.com",
    "fatima.sheikh@acedra.example": "fatima.sheikh.kamppro@gmail.com",
    "vikram.nair@acedra.example": "vikram.nair.kamppro@gmail.com",
    "anitha.rao@reva.in": "anitha.rao.reva@gmail.com",
    "suresh.hegde@reva.in": "suresh.hegde.reva@gmail.com",
    "aarav.sharma@reva.in": "aarav.sharma.reva@gmail.com",
}
# The four accounts on the sign-in page
DEMO_ACCOUNTS = [
    "kamppro.superadmin@gmail.com",  # KampPro super administrator
    "anitha.rao.reva@gmail.com",     # REVA University administrator
    "suresh.hegde.reva@gmail.com",   # REVA mentor (Aarav's mentor)
    "aarav.sharma.reva@gmail.com",   # REVA student
]

problem = validate_password_strength(DEMO_PASSWORD)
if problem:
    sys.exit(problem)

with tenant_context(None, bypass=True):
    db = SessionLocal()
    try:
        for old, new in EMAILS.items():
            user = db.query(User).filter(User.email == old).first()
            if not user:
                continue  # already moved, or not seeded
            if db.query(User).filter(User.email == new).first():
                print(f"  skipped: {new} is already taken")
                continue
            user.email = new
            for inv in db.query(Invitation).filter(Invitation.user_id == user.id).all():
                inv.email = new
            print(f"  email: {old} -> {new}")
        db.flush()
        hashed = get_password_hash(DEMO_PASSWORD)
        for email in DEMO_ACCOUNTS:
            user = db.query(User).filter(User.email == email).first()
            if not user:
                print(f"  missing: {email} (seed the database first)")
                continue
            user.hashed_password = hashed
            user.failed_login_count = 0
            user.locked_until = None
            print(f"  password set: {email}")
        db.commit()
    finally:
        db.close()
print(f"Demo password for the sign-in page accounts: {DEMO_PASSWORD}")
