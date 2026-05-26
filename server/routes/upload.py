import os
import uuid
import logging

from fastapi import APIRouter, UploadFile, HTTPException

from server.config import DEFAULT_MODEL, UPLOAD_DIR
from server.models.job import Job, JobCreate, JobStatus
from server.services.batch_processor import process_batch
from server.services.job_store import job_store

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/upload", tags=["upload"])


@router.post("/", response_model=Job)
async def upload_file(file: UploadFile, model: str | None = None):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    ext = file.filename.rsplit(".", 1)[-1].lower()
    if ext not in ("xlsx", "xls", "xlsm", "csv"):
        raise HTTPException(status_code=400, detail=f"Unsupported file type: .{ext}")

    job_id = str(uuid.uuid4())
    file_path = os.path.join(UPLOAD_DIR, f"{job_id}_{file.filename}")

    try:
        content = await file.read()
        with open(file_path, "wb") as f:
            f.write(content)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {e}")

    job = Job(
        id=job_id,
        filename=file.filename,
        mode="smart_parse",
        status=JobStatus.PENDING,
        metadata={"file_path": file_path, "file_size": len(content)},
        selected_model=model or DEFAULT_MODEL,
    )
    await job_store.save(job)
    logger.info(f"File uploaded: {file.filename} -> job {job_id} ({len(content)} bytes)")
    return job


@router.get("/jobs", response_model=list[Job])
async def list_jobs():
    return list(job_store.values())


@router.get("/jobs/{job_id}", response_model=Job)
async def get_job(job_id: str):
    if job_id not in job_store:
        raise HTTPException(status_code=404, detail="Job not found")
    return job_store[job_id]


@router.post("/batch")
async def upload_batch(files: list[UploadFile], mode: str = "smart_parse"):
    """Upload and process multiple Excel files in parallel."""
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    file_paths = []
    for file in files:
        if not file.filename:
            continue
        ext = file.filename.rsplit(".", 1)[-1].lower()
        if ext not in ("xlsx", "xls", "xlsm", "csv"):
            continue
        job_id = str(uuid.uuid4())
        file_path = os.path.join(UPLOAD_DIR, f"{job_id}_{file.filename}")
        try:
            content = await file.read()
            with open(file_path, "wb") as f:
                f.write(content)
            file_paths.append(file_path)
        except Exception as e:
            logger.warning("Failed to save %s: %s", file.filename, e)

    if not file_paths:
        raise HTTPException(status_code=400, detail="No valid files could be saved")

    result = await process_batch(file_paths, mode=mode)
    return result


def get_job_store() -> dict[str, Job]:
    """Backward-compatible dict access to the persistent job store."""
    return job_store.as_dict
