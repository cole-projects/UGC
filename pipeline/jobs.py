import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent

STAGES = ["scripts", "source_photo", "ninjachat", "chat", "assemble", "post"]

# Known jobs made before the creator field existed.
KNOWN_CREATORS = {
    "1793851127": "Ran",
}


def creator_name(job_id: str, brief: dict | None = None) -> str:
    brief = brief or {}
    name = (brief.get("created_by") or "").strip()
    if name:
        return name
    return KNOWN_CREATORS.get(job_id, "Cole")


def data_dir() -> Path:
    """Persistent disk on Railway (`/data`), otherwise the repo root."""
    env = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH") or os.environ.get("DATA_DIR")
    if env:
        return Path(env)
    if os.environ.get("RAILWAY_ENVIRONMENT"):
        return Path("/data")
    return ROOT


def jobs_dir() -> Path:
    path = data_dir() / "jobs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def status_file() -> Path:
    return jobs_dir() / "status.json"


def __getattr__(name):
    if name == "JOBS_DIR":
        return jobs_dir()
    if name == "STATUS_FILE":
        return status_file()
    raise AttributeError(name)


def new_job() -> str:
    job_id = str(int(time.time()))
    dest = jobs_dir() / job_id
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "checks").mkdir(exist_ok=True)
    (dest / "post").mkdir(exist_ok=True)
    _update_status(job_id, {s: "pending" for s in STAGES})
    return job_id


def job_dir(job_id: str) -> Path:
    return jobs_dir() / job_id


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
    path = status_file()
    if path.exists():
        return json.loads(path.read_text())
    return {}


def _update_status(job_id: str, stages: dict):
    data = _load_status()
    data[job_id] = stages
    _save_status(data)


def _save_status(data: dict):
    status_file().write_text(json.dumps(data, indent=2))
