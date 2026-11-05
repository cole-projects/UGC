#!/usr/bin/env python3
"""Copy finished Railway jobs into the local jobs/ folder."""
import json
import zipfile
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).parent
LOCAL_JOBS = ROOT / "jobs"
REMOTE = "https://ugc-production-8bad.up.railway.app"


def _dest_for(job: dict) -> Path:
    from pipeline.jobs import creator_folder, creator_name
    who = creator_name(job["job_id"], {"created_by": job.get("created_by")})
    return LOCAL_JOBS / creator_folder(who) / job["job_id"]


def pull() -> dict:
    LOCAL_JOBS.mkdir(exist_ok=True)
    remote_jobs = json.loads(urlopen(f"{REMOTE}/api/jobs", timeout=30).read())
    pulled, skipped = [], []
    for job in remote_jobs:
        dest = _dest_for(job)
        video = dest / "post" / "final.mp4"
        if video.exists() and video.stat().st_size > 10000:
            skipped.append(job["job_id"])
            continue
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "post").mkdir(exist_ok=True)
        raw = urlopen(f"{REMOTE}/api/jobs/{job['job_id']}/export", timeout=180).read()
        with zipfile.ZipFile(BytesIO(raw)) as zf:
            zf.extractall(dest)
        pulled.append(job["job_id"])

    _merge_status(remote_jobs)
    return {"pulled": pulled, "skipped": skipped, "remote": [j["job_id"] for j in remote_jobs]}


def _merge_status(remote_jobs: list[dict]):
    status_path = LOCAL_JOBS / "status.json"
    data = json.loads(status_path.read_text()) if status_path.exists() else {}
    for job in remote_jobs:
        job_id = job["job_id"]
        if job.get("has_video"):
            data[job_id] = {
                "scripts": "done",
                "source_photo": "done",
                "ninjachat": "done",
                "chat": "done",
                "assemble": "done",
                "post": "done",
            }
        elif job_id not in data:
            data[job_id] = {}
    status_path.write_text(json.dumps(data, indent=2))


if __name__ == "__main__":
    result = pull()
    print(f"Pulled {len(result['pulled'])} job(s) from Railway into jobs/.")
    if result["pulled"]:
        print("New:", ", ".join(result["pulled"]))
    if result["skipped"]:
        print("Already local:", ", ".join(result["skipped"]))
