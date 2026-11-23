"""
FastAPI web server for the NinjaChat UGC pipeline.
Run: python3 -m web.app
Opens automatically at http://localhost:8000
"""
import asyncio
import json
import os
import shutil
import webbrowser
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, UploadFile, File, Form, Request, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.formparsers import MultiPartParser

# Screen recordings and iPhone photos are larger than Starlette's 1MB default.
MultiPartParser.max_part_size = 200 * 1024 * 1024

import sys
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import jobs, config as cfg, streak as streak_mod
from web.hub import hub

app = FastAPI()
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")

# In-memory store of active job runners
_runners: dict[str, "JobRunner"] = {}
IDENTITY_COOKIE = "ugc_identity"


def _get_runner(job_id: str):
    runner = _runners.get(job_id)
    if runner is None:
        return None
    if hasattr(runner, "is_alive") and not runner.is_alive():
        _runners.pop(job_id, None)
        return None
    return runner


def _default_who() -> str:
    return "Ran" if os.environ.get("RAILWAY_ENVIRONMENT") else "Cole"


def actor_name(request: Request, override: str | None = None) -> str:
    raw = override or request.cookies.get(IDENTITY_COOKIE) or _default_who()
    return jobs.creator_name("session", {"created_by": raw})


def _json_with_identity(payload: dict, who: str) -> JSONResponse:
    resp = JSONResponse(payload)
    resp.set_cookie(IDENTITY_COOKIE, who, max_age=31536000, samesite="lax")
    return resp


def _error_event(err: dict) -> dict:
    """The saved failure as the event the dashboard shows (with a Try again button)."""
    return {
        "type": "error",
        "stage": err.get("stage") or "pipeline",
        "status": "error",
        "data": {"message": err.get("message") or "Something went wrong.", "retryable": True},
    }


def _job_snapshot(job_id: str) -> dict:
    job_d = jobs.job_dir(job_id)
    meta = jobs.load_job_meta(job_id)
    brief = meta.get("brief", {})
    collab = jobs.load_collab(job_id)
    status_data = {}
    if jobs.STATUS_FILE.exists():
        status_data = json.loads(jobs.STATUS_FILE.read_text()).get(job_id, {})
    ai_slots = jobs.uploaded_slots(job_id)
    last_event = jobs.waiting_event(job_id, meta=meta, collab=collab)
    live = _get_runner(job_id)
    if meta.get("last_error") and not live:
        last_event = _error_event(meta["last_error"])
    if live and live.current_event:
        live_event = jobs.normalize_event(live.current_event) or live.current_event
        if live_event.get("status") == "running":
            last_event = live_event
        else:
            last_event = jobs.attach_uploaded_files(job_id, live_event)
    return {
        "job_id": job_id,
        "meta": meta,
        "status": status_data,
        "owner": jobs.owner_name(job_id),
        "created_by": jobs.creator_name(job_id, brief),
        "collaborators": collab.get("collaborators") or [],
        "current_ui_step": collab.get("current_ui_step"),
        "current_actor_id": collab.get("current_actor_id"),
        "last_event": last_event,
        "presence": jobs.live_presence(collab),
        "activity": jobs.read_activity(job_id),
        "has_video": (job_d / "post" / "final.mp4").exists(),
        "has_source_photo": (job_d / "source.jpg").exists(),
        "has_chat": (job_d / "chat.mp4").exists(),
        "has_recording": (job_d / "app_demo.mp4").exists(),
        "ai_images": [str(job_d / f"image{i}.png") for i in ai_slots],
        "ai_slots": ai_slots,
    }


def _note(job_id: str, actor: str, action: str, stage: str, summary: str = "", extra: dict | None = None):
    line = jobs.append_activity(job_id, actor, action, stage, summary)
    hub.broadcast(job_id, {"type": "activity", "data": line})
    if extra:
        hub.broadcast(job_id, extra)
    return line


def _page() -> HTMLResponse:
    return HTMLResponse(
        (STATIC / "index.html").read_text(),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@app.get("/", response_class=HTMLResponse)
async def index():
    return _page()


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
async def job_page(job_id: str):
    return _page()


@app.get("/api/me")
async def get_me(request: Request):
    who = actor_name(request)
    return _json_with_identity({"name": who}, who)


@app.post("/api/me")
async def set_me(request: Request):
    data = await request.json()
    who = actor_name(request, data.get("name"))
    return _json_with_identity({"name": who}, who)


@app.post("/api/jobs")
async def create_job(request: Request):
    data = await request.json()
    created_by = actor_name(request, data.get("created_by"))
    job_id = jobs.new_job(created_by)
    jobs.touch_presence(job_id, created_by, "scripts")

    from web.runner import JobRunner
    runner = JobRunner(job_id)
    _runners[job_id] = runner

    brief = {
        "format": data.get("format", "home_project"),
        "person": data["person"],
        "idea": data["idea"],
        "created_by": created_by,
    }
    # Save the idea before Claude runs, so a failed or slow first step never loses it.
    jobs.save_job_meta(job_id, {"brief": brief})

    loop = asyncio.get_event_loop()
    hub.loop = loop
    runner.start(loop, brief)

    return _json_with_identity({"job_id": job_id}, created_by)


@app.get("/api/jobs/{job_id}/stream")
async def job_stream(job_id: str):
    runner = _get_runner(job_id)
    if not runner:
        raise HTTPException(404, "Job not found or already complete")

    async def event_generator() -> AsyncGenerator[str, None]:
        async for event in runner.events():
            yield f"data: {json.dumps(event)}\n\n"
        yield "data: {\"type\": \"stream_end\"}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        }
    )


@app.get("/api/jobs/{job_id}/live")
async def job_live(job_id: str):
    if not (jobs.job_dir(job_id) / "meta.json").exists():
        raise HTTPException(404, "Job not found")
    q = hub.subscribe(job_id)

    async def event_generator() -> AsyncGenerator[str, None]:
        snap = _job_snapshot(job_id)
        yield f"data: {json.dumps({'type': 'state', 'data': snap})}\n\n"
        last = snap.get("last_event")
        if last:
            # Replayed last_event on connect — never re-trigger boom / streak UI.
            replay = dict(last)
            if replay.get("stage") == "complete" and replay.get("status") == "done":
                payload = dict(replay.get("data") or {})
                payload["celebrate"] = False
                streak = dict(payload.get("streak") or {})
                if streak:
                    streak["bumped"] = False
                    payload["streak"] = streak
                replay["data"] = payload
            yield f"data: {json.dumps(replay)}\n\n"
        try:
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=10)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    yield f"data: {json.dumps({'type': 'ping'})}\n\n"
                    continue
                yield f"data: {json.dumps(event)}\n\n"
        finally:
            hub.unsubscribe(job_id, q)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


@app.post("/api/jobs/{job_id}/join")
async def join_job(job_id: str, request: Request):
    if not (jobs.job_dir(job_id) / "meta.json").exists():
        raise HTTPException(404, "Job not found")
    who = actor_name(request)
    added = jobs.add_collaborator(job_id, who, "editor")
    step = jobs.load_collab(job_id).get("current_ui_step") or "brief"
    if added and who != jobs.owner_name(job_id):
        _note(job_id, who, "joined", step, f"{who} opened the job")
    presence = jobs.touch_presence(job_id, who, step)
    hub.broadcast(job_id, {"type": "presence", "data": {"presence": presence}})
    return {"ok": True, "who": who, **_job_snapshot(job_id)}


@app.post("/api/jobs/{job_id}/presence")
async def ping_presence(job_id: str, request: Request):
    if not (jobs.job_dir(job_id) / "meta.json").exists():
        raise HTTPException(404, "Job not found")
    data = await request.json()
    who = actor_name(request)
    presence = jobs.touch_presence(job_id, who, data.get("ui_step"))
    hub.broadcast(job_id, {"type": "presence", "data": {"presence": presence}})
    return {"ok": True, "presence": presence}


@app.get("/api/jobs/{job_id}/activity")
async def get_activity(job_id: str):
    if not (jobs.job_dir(job_id) / "meta.json").exists():
        raise HTTPException(404, "Job not found")
    return {"activity": jobs.read_activity(job_id)}


@app.post("/api/jobs/{job_id}/script-draft")
async def save_script_draft(job_id: str, request: Request):
    if not (jobs.job_dir(job_id) / "meta.json").exists():
        raise HTTPException(404, "Job not found")
    data = await request.json()
    event = jobs.save_script_draft(
        job_id,
        data.get("contact_name") or "",
        data.get("messages") or [],
    )
    return {"ok": True, "last_event": event}


@app.post("/api/jobs/{job_id}/respond")
async def respond(job_id: str, request: Request):
    runner = _get_runner(job_id)
    if not runner:
        await resume_job(job_id)
        runner = _get_runner(job_id)
    if not runner:
        raise HTTPException(404, "Job not found")
    data = await request.json()
    if data.get("action") != "back":
        jobs.checkpoint_progress(job_id, data)
    if data.get("action") != "back" and not runner.is_waiting():
        if data.get("skip") or data.get("choice") is not None or data.get("done") or data.get("messages") is not None:
            runner.send_response(data)
            return {"ok": True, "queued": True}
        return {"ok": True, "ignored": True}
    who = actor_name(request)
    stage = jobs.load_collab(job_id).get("current_ui_step") or ""
    if data.get("action") != "back":
        summary = "continued"
        if data.get("choice") is not None:
            summary = f"picked option {data['choice']}"
        elif data.get("skip"):
            summary = "chose own photo"
        _note(job_id, who, "advanced_step", stage, f"{who} {summary}")
    runner.send_response(data)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/upload")
async def upload_image(
    job_id: str,
    request: Request,
    slot: int = Form(...),
    file: UploadFile = File(...),
):
    from PIL import Image, ImageOps
    import io
    job_d = jobs.job_dir(job_id)
    dest = job_d / f"image{slot}.png"
    data = await file.read()
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)  # fix iPhone rotation
    img = img.convert("RGB")
    img.save(dest, "PNG")
    who = actor_name(request)
    extra = {"type": "artifact", "data": {"kind": "image", "slot": slot, "actor": who}}
    _note(job_id, who, "uploaded_ai_image", "ninjachat", f"image{slot}.png", extra)
    jobs.attach_uploaded_files(job_id, persist=True)
    return {"ok": True, "path": str(dest)}


@app.post("/api/jobs/{job_id}/upload-recording")
async def upload_recording(job_id: str, request: Request, file: UploadFile = File(...)):
    job_d = jobs.job_dir(job_id)
    suffix = Path(file.filename).suffix.lower() or ".mp4"
    dest = job_d / f"app_demo{suffix}"
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    # Also save as app_demo.mp4 for assembly
    if suffix != ".mp4":
        import subprocess
        mp4 = job_d / "app_demo.mp4"
        subprocess.run(["ffmpeg", "-y", "-i", str(dest), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(mp4)], capture_output=True)
    who = actor_name(request)
    extra = {"type": "artifact", "data": {"kind": "recording", "actor": who}}
    _note(job_id, who, "uploaded_recording", "ninjachat", file.filename or "recording", extra)
    jobs.attach_uploaded_files(job_id, persist=True)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/source-upload")
async def upload_source(job_id: str, request: Request, file: UploadFile = File(...)):
    from PIL import Image, ImageOps
    import io
    job_d = jobs.job_dir(job_id)
    dest = job_d / "source.jpg"
    data = await file.read()
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)  # auto-rotate based on EXIF orientation
    img = img.convert("RGB")
    img.save(dest, "JPEG", quality=92)
    who = actor_name(request)
    extra = {"type": "artifact", "data": {"kind": "source", "actor": who}}
    _note(job_id, who, "uploaded_photo", "source_photo", "source.jpg", extra)
    jobs.attach_uploaded_files(job_id, persist=True)
    return {"ok": True}


@app.get("/api/jobs/{job_id}/source-photo")
async def get_source_photo(job_id: str):
    job_d = jobs.job_dir(job_id)
    src = job_d / "source.jpg"
    if src.exists():
        return FileResponse(str(src), headers={"Cache-Control": "no-store"})
    raise HTTPException(404, "No source photo yet")


@app.get("/api/jobs/{job_id}/image/{slot}")
async def get_ai_image(job_id: str, slot: int):
    job_d = jobs.job_dir(job_id)
    path = job_d / f"image{slot}.png"
    if not path.exists() and slot == 1:
        path = job_d / "image2.png"
    if path.exists():
        return FileResponse(str(path), headers={"Cache-Control": "no-store"})
    raise HTTPException(404, "No image yet")


@app.get("/api/jobs/{job_id}/video")
async def get_video(job_id: str):
    job_d = jobs.job_dir(job_id)
    video = job_d / "post" / "final.mp4"
    if video.exists():
        return FileResponse(str(video), media_type="video/mp4")
    raise HTTPException(404, "Video not ready")


@app.get("/api/jobs/{job_id}/export")
async def export_job(job_id: str):
    """Zip the job folder so it can be copied into a local jobs/ directory."""
    import io
    import zipfile

    job_d = jobs.job_dir(job_id)
    if not job_d.exists():
        raise HTTPException(404, "Job not found")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in job_d.rglob("*"):
            if path.is_file() and path.name != "state.json":
                zf.write(path, path.relative_to(job_d).as_posix())
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{job_id}.zip"'},
    )


@app.post("/api/sync-remote")
async def sync_remote():
    """Copy Railway jobs into this machine's jobs/ folder."""
    import os
    if os.environ.get("RAILWAY_ENVIRONMENT"):
        return {"ok": True, "pulled": [], "message": "Already running on Railway"}
    from pull_jobs import pull
    return {"ok": True, **pull()}


@app.get("/api/jobs/{job_id}/captions")
async def get_captions(job_id: str):
    job_d = jobs.job_dir(job_id)
    caps = job_d / "post" / "captions.md"
    if caps.exists():
        return {"captions": caps.read_text()}
    raise HTTPException(404, "Captions not ready")


@app.get("/api/jobs/{job_id}/state")
async def job_state(job_id: str):
    """Return the saved state of a job so the UI can resume it."""
    if not (jobs.job_dir(job_id) / "meta.json").exists():
        raise HTTPException(404, "Job not found")
    return _job_snapshot(job_id)


@app.post("/api/jobs/{job_id}/reset-stage")
async def reset_stage(job_id: str, request: Request):
    data = await request.json()
    stage = data.get("stage")
    if not stage:
        raise HTTPException(400, "stage required")
    jobs.reset_from(job_id, stage)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/back")
async def go_back(job_id: str, request: Request):
    """Reopen the previous funnel step and restart the job from there."""
    data = await request.json()
    from_stage = data.get("from") or ""
    target = {
        "photo": "scripts",
        "ninjachat": "source_photo",
        "script_review": "ninjachat",
        "chat": "chat",
        "assembly": "chat",
        "complete": "chat",
    }.get(from_stage)
    if not target:
        return {"ok": True, "home": True}

    jobs.reset_from(job_id, target)
    runner = _get_runner(job_id)
    if runner:
        runner.send_response({"action": "back"})

    who = actor_name(request)
    _note(job_id, who, "went_back", from_stage, f"{who} went back to {target}")
    meta = jobs.load_job_meta(job_id)
    brief = meta.get("brief", {})
    from web.runner import JobRunner
    new_runner = JobRunner(job_id)
    _runners[job_id] = new_runner
    new_runner.start(asyncio.get_event_loop(), brief)
    return {"ok": True, "reopened": target}


@app.post("/api/jobs/{job_id}/resume")
async def resume_job(job_id: str, request: Request):
    """Re-create a runner for an in-progress job and resume from last done stage.

    After a failure the job waits for an explicit Try again ({"retry": true}) instead of
    re-running on every page reconnect, so a broken step can't loop and re-bill Claude.
    """
    job_d = jobs.job_dir(job_id)
    if not job_d.exists():
        raise HTTPException(404, "Job not found")
    runner = _get_runner(job_id)
    if runner:
        last = runner.current_event or jobs.attach_uploaded_files(job_id)
        if last:
            hub.broadcast(job_id, last)
        return {"ok": True, "job_id": job_id, "already": True}

    meta = jobs.load_job_meta(job_id)
    brief = meta.get("brief", {})
    if not brief.get("idea"):
        raise HTTPException(410, "This video's idea was never saved. Start a new video.")

    if meta.get("last_error"):
        try:
            retry = bool((await request.json()).get("retry"))
        except Exception:
            retry = False
        if not retry:
            hub.broadcast(job_id, _error_event(meta["last_error"]))
            return {"ok": False, "job_id": job_id, "error": meta["last_error"].get("message")}
        meta.pop("last_error", None)
        jobs.save_job_meta(job_id, meta)

    from web.runner import JobRunner
    runner = JobRunner(job_id)
    _runners[job_id] = runner

    loop = asyncio.get_event_loop()
    hub.loop = loop
    runner.start(loop, brief)
    return {"ok": True, "job_id": job_id}


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str):
    import json as j, shutil as sh
    job_d = jobs.job_dir(job_id)
    if job_d.exists():
        sh.rmtree(job_d)
    status_file = jobs.STATUS_FILE
    if status_file.exists():
        data = j.loads(status_file.read_text())
        data.pop(job_id, None)
        status_file.write_text(j.dumps(data, indent=2))
    return {"ok": True}


@app.post("/api/jobs/{job_id}/posted")
async def set_posted(job_id: str, request: Request):
    """Toggle whether this finished video has been posted. Defaults to unchecked."""
    if not (jobs.job_dir(job_id) / "meta.json").exists():
        raise HTTPException(404, "Job not found")
    data = await request.json()
    posted = bool(data.get("posted"))
    meta = jobs.load_job_meta(job_id)
    meta["posted"] = posted
    jobs.save_job_meta(job_id, meta)
    return {"ok": True, "job_id": job_id, "posted": posted}


@app.get("/api/streak")
async def get_streak():
    """Ran's video-ready streak (visible to Cole and Ran)."""
    return streak_mod.snapshot()


@app.get("/api/jobs")
async def list_jobs():
    chronological = []
    for d in jobs.iter_job_dirs():
        meta = json.loads((d / "meta.json").read_text())
        brief = meta.get("brief", {})
        collab = jobs.load_collab(d.name)
        chronological.append({
            "job_id": d.name,
            "idea": brief.get("idea", ""),
            "person": brief.get("person", ""),
            "created_by": jobs.creator_name(d.name, brief),
            "has_video": (d / "post" / "final.mp4").exists(),
            "posted": bool(meta.get("posted")),
            "current_ui_step": collab.get("current_ui_step"),
            "here": [p["user_id"] for p in jobs.live_presence(collab)],
            "collaborators": [c.get("user_id") for c in (collab.get("collaborators") or [])],
        })
    counts = {}
    for item in chronological:
        name = item["created_by"]
        counts[name] = counts.get(name, 0) + 1
        item["creator_number"] = counts[name]
    chronological.reverse()
    return chronological


if __name__ == "__main__":
    import uvicorn
    webbrowser.open("http://localhost:8000")
    uvicorn.run("web.app:app", host="0.0.0.0", port=8000, reload=False)
