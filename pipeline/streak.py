"""Ran-only video streak: +1 when a Ran job hits video-ready, 24h to keep it alive."""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import jobs

STREAK_HOURS = 24
WINDOW_SEC = STREAK_HOURS * 3600


def _path() -> Path:
    return jobs.data_dir() / "streak.json"


def _empty() -> dict:
    return {
        "count": 0,
        "deadline_ts": 0.0,
        "credited_jobs": [],
        "last_job_id": None,
        "updated_at": 0.0,
    }


def _load_raw() -> dict:
    path = _path()
    if not path.exists():
        return _empty()
    try:
        data = json.loads(path.read_text())
    except Exception:
        return _empty()
    if not isinstance(data, dict):
        return _empty()
    out = _empty()
    out.update({k: data.get(k, out[k]) for k in out})
    if not isinstance(out["credited_jobs"], list):
        out["credited_jobs"] = []
    return out


def _save(data: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))


def _apply_expiry(data: dict, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    deadline = float(data.get("deadline_ts") or 0)
    count = int(data.get("count") or 0)
    if count > 0 and deadline and now >= deadline:
        data["count"] = 0
        data["deadline_ts"] = 0.0
        data["updated_at"] = now
    return data


def snapshot() -> dict:
    """Public streak state for the UI (always applies the 24h expiry)."""
    data = _apply_expiry(_load_raw())
    _save(data)
    now = time.time()
    deadline = float(data.get("deadline_ts") or 0)
    count = int(data.get("count") or 0)
    seconds_left = max(0, int(deadline - now)) if count > 0 and deadline else 0
    return {
        "maker": "Ran",
        "count": count,
        "deadline_ts": deadline,
        "seconds_left": seconds_left,
        "window_hours": STREAK_HOURS,
    }


def credit_ran_video(job_id: str, created_by: str | None) -> dict:
    """
    If this is a Ran job hitting video-ready for the first time, +1 and reset the 24h timer.
    Safe to call repeatedly for the same job.
    """
    who = jobs.creator_name(job_id, {"created_by": created_by or ""})
    snap = snapshot()
    if who != "Ran":
        return {**snap, "bumped": False, "previous_count": snap["count"], "reason": "not_ran"}

    data = _apply_expiry(_load_raw())
    credited = list(data.get("credited_jobs") or [])
    previous = int(data.get("count") or 0)
    if job_id in credited:
        return {**snapshot(), "bumped": False, "previous_count": previous, "reason": "already_credited"}

    now = time.time()
    new_count = previous + 1
    credited.append(job_id)
    # Keep the file from growing forever
    if len(credited) > 500:
        credited = credited[-500:]
    data.update({
        "count": new_count,
        "deadline_ts": now + WINDOW_SEC,
        "credited_jobs": credited,
        "last_job_id": job_id,
        "updated_at": now,
    })
    _save(data)
    out = snapshot()
    return {
        **out,
        "bumped": True,
        "previous_count": previous,
        "reason": "credited",
    }
