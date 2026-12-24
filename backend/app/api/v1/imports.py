import json
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import require_role
from app.core.database import get_db
from app.models.student_intelligence import ImportJob
from app.models.user import User, UserRole
from app.schemas.student_intelligence import ImportJobOut, ImportPreviewResult
from app.services.student_service import StudentIntelligenceService

router = APIRouter(prefix="/imports", tags=["Data Import Center"])


def _mapping(raw: Optional[str]):
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail="column_mapping must be a JSON object of source → field names.")
    return {str(k)[:100]: str(v)[:100] for k, v in data.items()}


@router.post("/preview", response_model=ImportPreviewResult)
def preview_data_import(
    file: UploadFile = File(...),
    import_type: str = Form("students"),
    column_mapping: Optional[str] = Form(None),
    current_user: User = Depends(require_role(UserRole.ADMIN.value)),
    db: Session = Depends(get_db),
) -> Any:
    """Upload CSV or Excel file to preview data, detect duplicates, and catch errors before committing."""
    service = StudentIntelligenceService(db)
    return service.preview_import_file(file, import_type, current_user, _mapping(column_mapping))


@router.post("/execute", response_model=ImportJobOut, status_code=status.HTTP_201_CREATED)
def execute_data_import(
    file: UploadFile = File(...),
    import_type: str = Form("students"),
    column_mapping: Optional[str] = Form(None),
    current_user: User = Depends(require_role(UserRole.ADMIN.value)),
    db: Session = Depends(get_db),
) -> Any:
    """Commit batch import into institutional database with row-level validation."""
    service = StudentIntelligenceService(db)
    job = service.execute_import(file, import_type, current_user, _mapping(column_mapping))
    return {
        "id": job.id,
        "filename": job.filename,
        "file_type": job.file_type,
        "import_type": job.import_type,
        "status": job.status,
        "total_rows": job.total_rows,
        "successful_rows": job.successful_rows,
        "failed_rows": job.failed_rows,
        "created_at": job.created_at,
        "error_count": len(job.errors),
    }


@router.get("/template/{template_type}")
def download_import_template(
    template_type: str,
    current_user: User = Depends(require_role(UserRole.ADMIN.value)),
    db: Session = Depends(get_db),
) -> Any:
    """Download standardized CSV template for bulk data imports."""
    service = StudentIntelligenceService(db)
    csv_content = service.generate_csv_template(template_type)
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=template_{template_type}.csv"},
    )


@router.get("/jobs", response_model=List[ImportJobOut])
def list_import_jobs(
    limit: int = 20,
    current_user: User = Depends(require_role(UserRole.ADMIN.value)),
    db: Session = Depends(get_db),
) -> Any:
    """Retrieve historical data import jobs and results."""
    jobs = db.query(ImportJob).order_by(ImportJob.created_at.desc()).limit(limit).all()
    return [
        {
            "id": j.id,
            "filename": j.filename,
            "file_type": j.file_type,
            "import_type": j.import_type,
            "status": j.status,
            "total_rows": j.total_rows,
            "successful_rows": j.successful_rows,
            "failed_rows": j.failed_rows,
            "created_at": j.created_at,
            "error_count": len(j.errors),
        }
        for j in jobs
    ]


# --- Smart Setup: departments, subjects, teachers and students in one upload --------------------------------
@router.get("/smart-setup/template")
def smart_setup_template(current_user: User = Depends(require_role(UserRole.ADMIN))):
    """An Excel workbook with one sheet per table and example rows."""
    from app.services.smart_setup import template_workbook
    return Response(content=template_workbook(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=instella_setup_template.xlsx"})


async def _smart_files(files: List[UploadFile]) -> list:
    if len(files) > 10:
        raise HTTPException(status_code=422, detail="Upload at most ten files at a time.")
    out = []
    for f in files:
        content = await f.read(10 * 1024 * 1024 + 1)
        if len(content) > 10 * 1024 * 1024:
            raise HTTPException(status_code=413, detail=f"{f.filename} is larger than 10 MB.")
        out.append((f.filename or "upload.csv", content))
    return out


@router.post("/smart-setup/preview")
async def smart_setup_preview(files: List[UploadFile] = File(...), create_departments: bool = Form(True),
                              allocate_mentors: bool = Form(True), db: Session = Depends(get_db),
                              current_user: User = Depends(require_role(UserRole.ADMIN))):
    """Recognise each file, match departments and plan everything. Nothing is written."""
    from app.services.smart_setup import SmartSetup
    return await run_in_threadpool(SmartSetup(db, current_user).plan, await _smart_files(files), apply=False,
                                             create_departments=create_departments, allocate_mentors=allocate_mentors)


@router.post("/smart-setup/execute")
async def smart_setup_execute(files: List[UploadFile] = File(...), create_departments: bool = Form(True),
                              allocate_mentors: bool = Form(True), db: Session = Depends(get_db),
                              current_user: User = Depends(require_role(UserRole.ADMIN))):
    """Carry out the plan in one transaction: all of it is saved, or none of it."""
    from app.services.smart_setup import SmartSetup
    try:
        return await run_in_threadpool(SmartSetup(db, current_user).plan, await _smart_files(files), apply=True,
                                                 create_departments=create_departments, allocate_mentors=allocate_mentors)
    except Exception:
        db.rollback()
        raise
