import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent


def data_dir() -> Path:
    """Persistent disk on Railway (`/data`), otherwise the repo root."""
    return Path(os.environ.get("RAILWAY_VOLUME_MOUNT_PATH") or os.environ.get("DATA_DIR") or ROOT)


JOBS_DIR = data_dir() / "jobs"
STATUS_FILE = JOBS_DIR / "status.json"

STAGES = ["scripts", "source_photo", "ninjachat", "chat", "assemble", "post"]


def new_job() -> str:
    job_id = str(int(time.time()))
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "checks").mkdir(exist_ok=True)
    (job_dir / "post").mkdir(exist_ok=True)
    _update_status(job_id, {s: "pending" for s in STAGES})
    return job_id


def job_dir(job_id: str) -> Path:
    return JOBS_DIR / job_id


def mark(job_id: str, stage: str, status: str):
    status_data = _load_status()
    if job_id not in status_data:
        status_data[job_id] = {}
    status_data[job_id][stage] = status
    _save_status(status_data)


def is_done(job_id: str, stage: str) -> bool:
    status_data = _load_status()
    return status_data.get(job_id, {}).get(stage) == "done"


def load_job_meta(job_id: str) -> dict:
    meta_path = job_dir(job_id) / "meta.json"
    if meta_path.exists():
        return json.loads(meta_path.read_text())
    return {}


def save_job_meta(job_id: str, meta: dict):
    (job_dir(job_id) / "meta.json").write_text(json.dumps(meta, indent=2))


def _load_status() -> dict:
    if STATUS_FILE.exists():
        return json.loads(STATUS_FILE.read_text())
    return {}


def _update_status(job_id: str, stages: dict):
    data = _load_status()
    data[job_id] = stages
    _save_status(data)


def _save_status(data: dict):
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.write_text(json.dumps(data, indent=2))
