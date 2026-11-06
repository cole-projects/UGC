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


PRESENCE_TTL = 20


def new_job(created_by: str = "Cole") -> str:
    job_id = str(int(time.time()))
    owner = creator_name(job_id, {"created_by": created_by})
    dest = jobs_dir() / creator_folder(owner) / job_id
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "checks").mkdir(exist_ok=True)
    (dest / "post").mkdir(exist_ok=True)
    _update_status(job_id, {s: "pending" for s in STAGES})
    save_collab(job_id, _empty_collab(owner))
    append_activity(job_id, owner, "created_job", "brief", f"{owner} started this video")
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


def _empty_collab(owner: str) -> dict:
    return {
        "current_ui_step": "brief",
        "current_actor_id": owner,
        "last_event": None,
        "presence": {},
        "collaborators": [{"user_id": owner, "role": "owner", "added_at": time.time()}],
    }


def collab_path(job_id: str) -> Path:
    return job_dir(job_id) / "collab.json"


def load_collab(job_id: str) -> dict:
    path = collab_path(job_id)
    if path.exists():
        try:
            data = json.loads(path.read_text())
        except Exception:
            data = {}
        if data.get("collaborators"):
            return data
    meta = load_job_meta(job_id)
    owner = creator_name(job_id, meta.get("brief"))
    data = _empty_collab(owner)
    save_collab(job_id, data)
    return data


def save_collab(job_id: str, data: dict):
    dest = job_dir(job_id)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "collab.json").write_text(json.dumps(data, indent=2))


def add_collaborator(job_id: str, user_id: str, role: str = "editor") -> bool:
    user_id = creator_name(job_id, {"created_by": user_id})
    data = load_collab(job_id)
    existing = {c.get("user_id") for c in data.get("collaborators") or []}
    if user_id in existing:
        return False
    data.setdefault("collaborators", []).append({
        "user_id": user_id,
        "role": role,
        "added_at": time.time(),
    })
    save_collab(job_id, data)
    return True


def live_presence(data: dict | None = None, job_id: str | None = None) -> list[dict]:
    if data is None and job_id:
        data = load_collab(job_id)
    data = data or {}
    now = time.time()
    out = []
    for name, info in (data.get("presence") or {}).items():
        seen = float(info.get("last_seen") or 0)
        if now - seen <= PRESENCE_TTL:
            out.append({
                "user_id": name,
                "ui_step": info.get("ui_step"),
                "last_seen": seen,
            })
    return out


def touch_presence(job_id: str, user_id: str, ui_step: str | None = None) -> list[dict]:
    user_id = creator_name(job_id, {"created_by": user_id})
    data = load_collab(job_id)
    data.setdefault("presence", {})[user_id] = {
        "ui_step": ui_step or data.get("current_ui_step"),
        "last_seen": time.time(),
    }
    save_collab(job_id, data)
    return live_presence(data)


def remember_event(job_id: str, event: dict, actor: str | None = None):
    status = event.get("status")
    stage = event.get("stage")
    keep = status in ("waiting", "waiting_upload") or (
        stage == "complete" and status == "done"
    )
    if not keep:
        if actor:
            data = load_collab(job_id)
            data["current_actor_id"] = actor
            save_collab(job_id, data)
        return
    data = load_collab(job_id)
    data["last_event"] = event
    data["current_ui_step"] = stage
    if actor:
        data["current_actor_id"] = actor
    save_collab(job_id, data)


def append_activity(job_id: str, actor: str, action: str, stage: str, summary: str = "") -> dict:
    line = {
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "actor": actor,
        "action": action,
        "stage": stage or "",
        "summary": summary or "",
    }
    path = job_dir(job_id) / "activity.jsonl"
    with path.open("a") as f:
        f.write(json.dumps(line) + "\n")
    return line


def read_activity(job_id: str, limit: int = 40) -> list[dict]:
    path = job_dir(job_id) / "activity.jsonl"
    if not path.exists():
        return []
    rows = []
    for raw in path.read_text().splitlines()[-limit:]:
        try:
            rows.append(json.loads(raw))
        except Exception:
            pass
    rows.reverse()
    return rows


def owner_name(job_id: str) -> str:
    meta = load_job_meta(job_id)
    return creator_name(job_id, meta.get("brief"))
