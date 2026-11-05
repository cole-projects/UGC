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

CREATOR_FOLDERS = ("cole", "ran")


def creator_name(job_id: str, brief: dict | None = None) -> str:
    """Cole's jobs are Cole. Anyone else, including Ran, is Ran."""
    brief = brief or {}
    name = (brief.get("created_by") or "").strip()
    if name.lower() == "cole":
        return "Cole"
    if name.lower() == "ran":
        return "Ran"
    if name:
        return "Ran"
    return KNOWN_CREATORS.get(job_id, "Cole")


def creator_folder(created_by: str) -> str:
    return "cole" if (created_by or "").strip().lower() == "cole" else "ran"


def data_dir() -> Path:
    """Persistent disk on Railway (`/data`), otherwise the repo root."""
    env = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH") or os.environ.get("DATA_DIR")
    if env:
        return Path(env)
    if os.environ.get("RAILWAY_ENVIRONMENT"):
        return Path("/data")
    return ROOT


_migrated = False


def jobs_dir() -> Path:
    path = data_dir() / "jobs"
    path.mkdir(parents=True, exist_ok=True)
    _migrate_into_creator_folders(path)
    return path


def _migrate_into_creator_folders(root: Path):
    """Move legacy jobs/<id> folders into jobs/cole or jobs/ran."""
    global _migrated
    if _migrated:
        return
    _migrated = True
    for folder in CREATOR_FOLDERS:
        (root / folder).mkdir(exist_ok=True)
    for child in list(root.iterdir()):
        if not child.is_dir() or child.name in CREATOR_FOLDERS:
            continue
        if not child.name.isdigit():
            continue
        brief = {}
        meta_path = child / "meta.json"
        if meta_path.exists():
            try:
                brief = json.loads(meta_path.read_text()).get("brief", {})
            except Exception:
                brief = {}
        dest = root / creator_folder(creator_name(child.name, brief)) / child.name
        if dest.exists():
            continue
        dest.parent.mkdir(exist_ok=True)
        child.rename(dest)


def status_file() -> Path:
    return jobs_dir() / "status.json"


def __getattr__(name):
    if name == "JOBS_DIR":
        return jobs_dir()
    if name == "STATUS_FILE":
        return status_file()
    raise AttributeError(name)


def new_job(created_by: str = "Cole") -> str:
    job_id = str(int(time.time()))
    dest = jobs_dir() / creator_folder(creator_name(job_id, {"created_by": created_by})) / job_id
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "checks").mkdir(exist_ok=True)
    (dest / "post").mkdir(exist_ok=True)
    _update_status(job_id, {s: "pending" for s in STAGES})
    return job_id


def job_dir(job_id: str) -> Path:
    root = jobs_dir()
    for folder in CREATOR_FOLDERS:
        path = root / folder / job_id
        if path.exists():
            return path
    legacy = root / job_id
    if legacy.exists():
        return legacy
    return root / "ran" / job_id


def iter_job_dirs():
    root = jobs_dir()
    found = []
    for folder in CREATOR_FOLDERS:
        group = root / folder
        if not group.exists():
            continue
        for d in group.iterdir():
            if d.is_dir() and (d / "meta.json").exists():
                found.append(d)
    for d in root.iterdir():
        if d.is_dir() and d.name.isdigit() and (d / "meta.json").exists():
            found.append(d)
    return sorted(found, key=lambda p: p.name)


DOWNSTREAM = {
    "scripts": ["source_photo", "ninjachat", "chat", "assemble", "post"],
    "source_photo": ["ninjachat", "chat", "assemble", "post"],
    "ninjachat": ["chat", "assemble", "post"],
    "chat": ["assemble", "post"],
    "assemble": ["post"],
}


def reset_from(job_id: str, stage: str):
    """Reopen a stage and clear every step after it."""
    mark(job_id, stage, "pending")
    for later in DOWNSTREAM.get(stage, []):
        mark(job_id, later, "pending")
    if stage == "source_photo":
        meta = load_job_meta(job_id)
        meta["reopen_stage"] = "source_photo"
        save_job_meta(job_id, meta)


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
