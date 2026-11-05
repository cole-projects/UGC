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

from pipeline import jobs, config as cfg

app = FastAPI()
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")

# In-memory store of active job runners
_runners: dict[str, "JobRunner"] = {}


def _get_runner(job_id: str):
    from web.runner import JobRunner
    return _runners.get(job_id)


@app.get("/", response_class=HTMLResponse)
async def index():
    return (STATIC / "index.html").read_text()


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
async def job_page(job_id: str):
    return (STATIC / "index.html").read_text()


@app.post("/api/jobs")
async def create_job(request: Request):
    data = await request.json()
    default_creator = "Ran" if os.environ.get("RAILWAY_ENVIRONMENT") else "Cole"
    created_by = jobs.creator_name("new", {"created_by": data.get("created_by") or default_creator})
    job_id = jobs.new_job(created_by)

    from web.runner import JobRunner
    runner = JobRunner(job_id)
    _runners[job_id] = runner

    loop = asyncio.get_event_loop()
    runner.start(loop, {
        "format": data.get("format", "home_project"),
        "person": data["person"],
        "idea": data["idea"],
        "created_by": created_by,
    })

    return {"job_id": job_id}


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


@app.post("/api/jobs/{job_id}/photo-search")
async def photo_search(job_id: str, request: Request):
    data = await request.json()
    term = data.get("term", "")
    job_d = jobs.job_dir(job_id)
    from pipeline import photo
    candidates = photo.search_pinterest([term], term, job_d)
    return {"candidates": candidates}


@app.post("/api/jobs/{job_id}/respond")
async def respond(job_id: str, request: Request):
    runner = _get_runner(job_id)
    if not runner:
        raise HTTPException(404, "Job not found")
    data = await request.json()
    runner.send_response(data)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/upload")
async def upload_image(
    job_id: str,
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
    return {"ok": True, "path": str(dest)}


@app.post("/api/jobs/{job_id}/upload-recording")
async def upload_recording(job_id: str, file: UploadFile = File(...)):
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
    return {"ok": True}


@app.post("/api/jobs/{job_id}/source-upload")
async def upload_source(job_id: str, file: UploadFile = File(...)):
    from PIL import Image, ImageOps
    import io
    job_d = jobs.job_dir(job_id)
    dest = job_d / "source.jpg"
    data = await file.read()
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)  # auto-rotate based on EXIF orientation
    img = img.convert("RGB")
    img.save(dest, "JPEG", quality=92)
    return {"ok": True}


@app.get("/api/jobs/{job_id}/source-photo")
async def get_source_photo(job_id: str):
    job_d = jobs.job_dir(job_id)
    src = job_d / "source.jpg"
    if src.exists():
        return FileResponse(str(src))
    raise HTTPException(404, "No source photo yet")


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
    import json as j
    job_d = jobs.job_dir(job_id)
    meta_path = job_d / "meta.json"
    if not meta_path.exists():
        raise HTTPException(404, "Job not found")

    meta = j.loads(meta_path.read_text())
    status_data = {}
    status_file = jobs.STATUS_FILE
    if status_file.exists():
        all_status = j.loads(status_file.read_text())
        status_data = all_status.get(job_id, {})

    return {
        "job_id": job_id,
        "meta": meta,
        "status": status_data,
        "has_video": (job_d / "post" / "final.mp4").exists(),
        "has_source_photo": (job_d / "source.jpg").exists(),
        "has_chat": (job_d / "chat.mp4").exists(),
        "ai_images": [str(p) for p in [job_d / "image1.png", job_d / "image2.png"] if p.exists()],
    }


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

    meta = jobs.load_job_meta(job_id)
    brief = meta.get("brief", {})
    from web.runner import JobRunner
    new_runner = JobRunner(job_id)
    _runners[job_id] = new_runner
    new_runner.start(asyncio.get_event_loop(), brief)
    return {"ok": True, "reopened": target}


@app.post("/api/jobs/{job_id}/resume")
async def resume_job(job_id: str):
    """Re-create a runner for an in-progress job and resume from last done stage."""
    import json as j
    job_d = jobs.job_dir(job_id)
    if not job_d.exists():
        raise HTTPException(404, "Job not found")

    meta = j.loads((job_d / "meta.json").read_text()) if (job_d / "meta.json").exists() else {}
    brief = meta.get("brief", {})

    from web.runner import JobRunner
    runner = JobRunner(job_id)
    _runners[job_id] = runner

    loop = asyncio.get_event_loop()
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


@app.get("/api/jobs")
async def list_jobs():
    chronological = []
    for d in jobs.iter_job_dirs():
        import json as j
        meta = j.loads((d / "meta.json").read_text())
        brief = meta.get("brief", {})
        chronological.append({
            "job_id": d.name,
            "idea": brief.get("idea", ""),
            "person": brief.get("person", ""),
            "created_by": jobs.creator_name(d.name, brief),
            "has_video": (d / "post" / "final.mp4").exists(),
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
