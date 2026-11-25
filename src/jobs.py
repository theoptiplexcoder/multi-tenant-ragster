
import threading
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import TypedDict

class JobStatus(str, Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"

class Job(TypedDict):
    job_id: str
    tenant_id: str
    status: JobStatus
    source: str
    chunks_indexed: int | None
    error: str | None
    created_at: str
    updated_at: str

_JOBS: dict[str, Job] = {}

_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_job(tenant_id: str, source: str) -> Job:
    job = Job(
        job_id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        status=JobStatus.QUEUED,
        source=source,
        chunks_indexed=None,
        error=None,
        created_at=_now(),
        updated_at=_now(),
    )
    with _LOCK:
        _JOBS[job["job_id"]] = job
    return job




def update_job(job_id: str, **fields) -> None:
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is None:
            return
        job.update(fields)
        job["updated_at"] = _now()


def get_job(job_id: str, tenant_id: str) -> Job | None:
    with _LOCK:
        job = _JOBS.get(job_id)
    if job is None or job["tenant_id"] != tenant_id:
        return None
    return job

def list_jobs(tenant_id: str) -> list[Job]:
    with _LOCK:
        return [j for j in _JOBS.values() if j["tenant_id"] == tenant_id]
