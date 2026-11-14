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


def clear_chat_outputs(job_id: str):
    """Delete recorded chat / final video so those stages actually re-run."""
    job_d = job_dir(job_id)
    for path in (
        job_d / "chat.mp4",
        job_d / "post" / "final.mp4",
        job_d / "post" / "captions.md",
    ):
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass
    meta = load_job_meta(job_id)
    if "sfx_timings" in meta:
        meta.pop("sfx_timings", None)
        save_job_meta(job_id, meta)
    # Drop a stale complete/chat last_event so reopen lands on script review.
    data = load_collab(job_id)
    last = data.get("last_event") or {}
    if last.get("stage") in ("complete", "post", "assembly", "chat", "script_review"):
        data["last_event"] = None
        data["current_ui_step"] = "script_review"
        save_collab(job_id, data)


def reset_from(job_id: str, stage: str):
    """Reopen a stage and clear every step after it."""
    mark(job_id, stage, "pending")
    later = DOWNSTREAM.get(stage, [])
    for s in later:
        mark(job_id, s, "pending")
    # File existence alone skips chat/assemble — wipe outputs when those reopen.
    if stage == "chat" or "chat" in later:
        clear_chat_outputs(job_id)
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
        if data:
            if not data.get("collaborators"):
                owner = creator_name(job_id, load_job_meta(job_id).get("brief"))
                data["collaborators"] = [{
                    "user_id": owner,
                    "role": "owner",
                    "added_at": time.time(),
                }]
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


def uploaded_slots(job_id: str) -> list[int]:
    job_d = job_dir(job_id)
    if (job_d / "image1.png").exists() or (job_d / "image2.png").exists():
        return [1]
    return []


def has_recording_file(job_id: str) -> bool:
    return (job_dir(job_id) / "app_demo.mp4").exists()


def attach_uploaded_files(job_id: str, event: dict | None = None, persist: bool = False) -> dict | None:
    """Keep the waiting screen in sync with photos already on disk."""
    data = load_collab(job_id)
    event = event if event is not None else data.get("last_event")
    if not event:
        return event
    payload = dict(event.get("data") or {})
    payload["ai_slots"] = uploaded_slots(job_id)
    payload["has_recording"] = has_recording_file(job_id)
    payload["has_source_photo"] = (job_dir(job_id) / "source.jpg").exists()
    event = {**event, "data": payload}
    if persist:
        data["last_event"] = event
        save_collab(job_id, data)
    return event


def remember_event(job_id: str, event: dict, actor: str | None = None):
    status = event.get("status")
    stage = event.get("stage")
    keep = status in ("waiting", "waiting_upload", "running") or (
        stage == "complete" and status == "done"
    )
    if not keep:
        if actor:
            data = load_collab(job_id)
            data["current_actor_id"] = actor
            save_collab(job_id, data)
        return
    stored = normalize_event(event) or event
    # Reopening a finished job must not replay boom / streak interstitial.
    if stage == "complete" and status == "done":
        payload = dict(stored.get("data") or {})
        payload["celebrate"] = False
        streak = dict(payload.get("streak") or {})
        if streak:
            streak["bumped"] = False
            payload["streak"] = streak
        stored = {**stored, "data": payload}
    data = load_collab(job_id)
    data["last_event"] = stored
    data["current_ui_step"] = stage
    if actor:
        data["current_actor_id"] = actor
    save_collab(job_id, data)


def normalize_event(event: dict | None) -> dict | None:
    """Old Pinterest waiting screens become the own-photo upload step."""
    if not event:
        return None
    if event.get("stage") == "photo" and event.get("status") in ("waiting", "running"):
        payload = dict(event.get("data") or {})
        payload.pop("candidates", None)
        payload["message"] = payload.get("message") or (
            "Drop the source photo you'll edit in NinjaChat, then click Continue."
        )
        return {**event, "status": "waiting_upload", "data": payload}
    return event


def rebuild_waiting_event(job_id: str, meta: dict | None = None) -> dict | None:
    """Rebuild the screen a job should open to from files on disk."""
    job_d = job_dir(job_id)
    meta = meta if meta is not None else load_job_meta(job_id)
    brief = meta.get("brief") or {}
    script = meta.get("script") or {}
    status = _load_status().get(job_id, {})
    if (job_d / "post" / "final.mp4").exists() or status.get("post") == "done":
        captions = ""
        caps = job_d / "post" / "captions.md"
        if caps.exists():
            captions = caps.read_text()
        return {
            "type": "stage_update",
            "stage": "complete",
            "status": "done",
            "data": {
                "job_id": job_id,
                "video_path": str(job_d / "post" / "final.mp4"),
                "captions": captions,
                "celebrate": False,
            },
        }
    if status.get("assemble") == "done":
        return {"type": "stage_update", "stage": "post", "status": "running", "data": {}}
    if status.get("chat") == "done":
        return {"type": "stage_update", "stage": "assembly", "status": "running", "data": {}}
    if status.get("ninjachat") == "done":
        return {
            "type": "stage_update",
            "stage": "script_review",
            "status": "waiting",
            "data": {
                "contact_name": script.get("contact_name") or "",
                "messages": script.get("messages") or [],
                "ai_image_count": len(uploaded_slots(job_id)),
            },
        }
    if status.get("source_photo") == "done":
        return {
            "type": "stage_update",
            "stage": "ninjachat",
            "status": "waiting",
            "data": {
                "image_prompts": script.get("image_prompts") or [],
                "source_photo": str(job_d / "source.jpg"),
                "job_id": job_id,
                "ai_slots": uploaded_slots(job_id),
                "has_recording": has_recording_file(job_id),
            },
        }
    if status.get("scripts") == "done":
        return {
            "type": "stage_update",
            "stage": "photo",
            "status": "waiting_upload",
            "data": {
                "message": "Drop the source photo you'll edit in NinjaChat, then click Continue."
            },
        }
    scripts = meta.get("scripts") or []
    if scripts:
        return {
            "type": "stage_update",
            "stage": "scripts",
            "status": "waiting",
            "data": {"scripts": scripts},
        }
    return {
        "type": "stage_update",
        "stage": "scripts",
        "status": "running",
        "data": {},
    }


def waiting_event(job_id: str, meta: dict | None = None, collab: dict | None = None) -> dict | None:
    data = collab if collab is not None else load_collab(job_id)
    raw = data.get("last_event")
    event = normalize_event(raw)
    changed = False
    if not event:
        event = rebuild_waiting_event(job_id, meta)
        changed = bool(event)
    elif raw and (
        event.get("status") != raw.get("status")
        or "candidates" in (raw.get("data") or {})
    ):
        changed = True
    if changed and event:
        data["last_event"] = event
        data["current_ui_step"] = event.get("stage")
        save_collab(job_id, data)
    return attach_uploaded_files(job_id, event)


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


def checkpoint_progress(job_id: str, data: dict | None = None) -> dict | None:
    """Write the user's last action to disk so leaving the job does not lose it."""
    data = data or {}
    if data.get("action") == "back":
        return None
    step = (load_collab(job_id).get("current_ui_step") or "").strip()
    meta = load_job_meta(job_id)
    job_d = job_dir(job_id)

    if data.get("choice") is not None and step in ("scripts", "brief", ""):
        scripts = meta.get("scripts") or []
        try:
            idx = int(data["choice"])
        except (TypeError, ValueError):
            idx = -1
        if 0 <= idx < len(scripts):
            from pipeline.draft import _force_one_photo
            chosen = _force_one_photo(scripts[idx])
            meta["script"] = chosen
            save_job_meta(job_id, meta)
            mark(job_id, "scripts", "done")
            event = {
                "type": "stage_update",
                "stage": "photo",
                "status": "waiting_upload",
                "data": {
                    "message": "Drop the source photo you'll edit in NinjaChat, then click Continue."
                },
            }
            remember_event(job_id, event)
            return event

    if data.get("done") and step in ("photo", "source_photo"):
        src = job_d / "source.jpg"
        if src.exists():
            meta["source_photo"] = str(src)
            save_job_meta(job_id, meta)
            mark(job_id, "source_photo", "done")
            script = meta.get("script") or {}
            event = {
                "type": "stage_update",
                "stage": "ninjachat",
                "status": "waiting",
                "data": {
                    "image_prompts": script.get("image_prompts") or [],
                    "source_photo": str(src),
                    "job_id": job_id,
                    "ai_slots": uploaded_slots(job_id),
                    "has_recording": has_recording_file(job_id),
                },
            }
            remember_event(job_id, event)
            return event

    if data.get("done") and step == "ninjachat":
        ai = [p for p in (job_d / "image1.png", job_d / "image2.png") if p.exists()][:1]
        meta["ai_images"] = [str(p) for p in ai]
        save_job_meta(job_id, meta)
        mark(job_id, "ninjachat", "done")
        script = meta.get("script") or {}
        event = {
            "type": "stage_update",
            "stage": "script_review",
            "status": "waiting",
            "data": {
                "contact_name": script.get("contact_name") or "",
                "messages": script.get("messages") or [],
                "ai_image_count": len(uploaded_slots(job_id)),
            },
        }
        remember_event(job_id, event)
        return event

    if data.get("messages") is not None or data.get("contact_name"):
        if step in ("script_review", "chat", ""):
            return save_script_draft(
                job_id,
                data.get("contact_name") or "",
                data.get("messages") or [],
            )
    return None


def save_script_draft(job_id: str, contact_name: str, messages: list) -> dict:
    """Keep Review Script text even if he leaves before Record Chat."""
    from pipeline.simulator import one_photo_messages
    messages = one_photo_messages(messages)
    meta = load_job_meta(job_id)
    script = meta.get("script") or {}
    script["contact_name"] = contact_name
    script["messages"] = messages
    meta["script"] = script
    save_job_meta(job_id, meta)
    data = load_collab(job_id)
    event = data.get("last_event") or {}
    payload = event.get("data") or {}
    payload["contact_name"] = contact_name
    payload["messages"] = messages
    event["data"] = payload
    event["type"] = event.get("type") or "stage_update"
    event["stage"] = "script_review"
    event["status"] = "waiting"
    data["last_event"] = event
    data["current_ui_step"] = "script_review"
    save_collab(job_id, data)
    return event
