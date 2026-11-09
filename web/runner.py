"""
Pipeline runner that executes stages in a background thread and
communicates with the web UI via an event queue (SSE) and a
response queue (browser -> pipeline).
"""
import asyncio
import json
import threading
import traceback
from pathlib import Path
from queue import Queue, Empty

ROOT = Path(__file__).parent.parent


class BackRequested(Exception):
    """Raised when the user goes back to an earlier step."""


class JobRunner:
    def __init__(self, job_id: str):
        self.job_id = job_id
        self._events: asyncio.Queue = asyncio.Queue()   # pipeline -> browser (SSE)
        self._response: Queue = Queue()                  # browser -> pipeline (blocking)
        self._loop = None
        self._thread = None
        self.current_event = None
        self._waiting = False

    # ------------------------------------------------------------------
    # Called from FastAPI (async context) to send data to browser
    # ------------------------------------------------------------------
    async def events(self):
        """Async generator yielding SSE events."""
        while True:
            event = await self._events.get()
            if event is None:
                break
            yield event

    def is_alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def is_waiting(self) -> bool:
        return self._waiting and self.is_alive()

    def send_response(self, data: dict):
        """Called by FastAPI endpoint when browser sends a choice."""
        self._response.put(data)

    # ------------------------------------------------------------------
    # Called from background thread (pipeline context)
    # ------------------------------------------------------------------
    def emit(self, event_type: str, stage: str, status: str, data: dict = None):
        """Push an SSE event to every open tab on this job."""
        payload = {"type": event_type, "stage": stage, "status": status, "data": data or {}}
        self.current_event = payload
        if self._loop:
            asyncio.run_coroutine_threadsafe(
                self._events.put(payload), self._loop
            )
        from pipeline import jobs
        from web.hub import hub
        jobs.remember_event(self.job_id, payload)
        hub.loop = hub.loop or self._loop
        hub.broadcast(self.job_id, payload)

    def wait_for_response(self, timeout: float = 3600.0) -> dict:
        """Block the pipeline thread until browser sends a response."""
        self._waiting = True
        try:
            data = self._response.get(timeout=timeout)
        except Empty:
            raise TimeoutError("Timed out waiting for user response")
        finally:
            self._waiting = False
        if data.get("action") == "back":
            raise BackRequested()
        return data

    def done(self):
        """Signal SSE stream to close."""
        if self._loop:
            asyncio.run_coroutine_threadsafe(self._events.put(None), self._loop)

    # ------------------------------------------------------------------
    # Start
    # ------------------------------------------------------------------
    def start(self, loop: asyncio.AbstractEventLoop, brief: dict):
        self._loop = loop
        self._thread = threading.Thread(
            target=self._run, args=(brief,), daemon=True
        )
        self._thread.start()

    def _run(self, brief: dict):
        try:
            self._pipeline(brief)
        except BackRequested:
            pass
        except Exception as e:
            self.emit("error", "pipeline", "error", {"message": str(e), "trace": traceback.format_exc()})
        finally:
            self.done()

    def _pipeline(self, brief: dict):
        import sys
        sys.path.insert(0, str(ROOT))
        from pipeline import config as cfg, jobs, draft, photo, simulator, assemble, post
        import asyncio as aio

        job_id = self.job_id
        job_d = jobs.job_dir(job_id)
        defaults = cfg.defaults()

        # ── Stage 1: Draft scripts ──────────────────────────────────────
        if jobs.is_done(job_id, "scripts"):
            meta = jobs.load_job_meta(job_id)
            chosen = meta.get("script")
            if not chosen:
                jobs.mark(job_id, "scripts", "pending")
                existing = meta.get("scripts")
                if existing:
                    self.emit("stage_update", "scripts", "waiting", {"scripts": existing})
                    response = self.wait_for_response()
                    chosen = existing[int(response["choice"])]
                    chosen = draft._force_one_photo(chosen)
                else:
                    self.emit("stage_update", "scripts", "running")
                    scripts = draft.draft_scripts(brief["format"], brief["person"], brief["idea"])
                    jobs.save_job_meta(job_id, {**jobs.load_job_meta(job_id), "scripts": scripts})
                    self.emit("stage_update", "scripts", "waiting", {"scripts": scripts})
                    response = self.wait_for_response()
                    chosen = scripts[int(response["choice"])]
                jobs.save_job_meta(job_id, {**jobs.load_job_meta(job_id), "script": chosen})
                jobs.mark(job_id, "scripts", "done")
            else:
                chosen = draft._force_one_photo(chosen)
            self.emit("stage_update", "scripts", "done", {"chosen": chosen})
        else:
            meta = jobs.load_job_meta(job_id)
            existing = meta.get("scripts")
            if existing:
                scripts = existing
                self.emit("stage_update", "scripts", "waiting", {"scripts": scripts})
            else:
                self.emit("stage_update", "scripts", "running")
                scripts = draft.draft_scripts(brief["format"], brief["person"], brief["idea"])
                jobs.save_job_meta(job_id, {**meta, "brief": brief, "scripts": scripts})
                self.emit("stage_update", "scripts", "waiting", {"scripts": scripts})
            response = self.wait_for_response()
            chosen = scripts[int(response["choice"])]
            chosen = draft._force_one_photo(chosen)

            violations = draft.check_content_rules(chosen)
            if violations:
                self.emit("stage_update", "scripts", "violations", {"violations": violations})
                response = self.wait_for_response()
                chosen = scripts[int(response["choice"])]
                chosen = draft._force_one_photo(chosen)

            jobs.save_job_meta(job_id, {**jobs.load_job_meta(job_id), "brief": brief, "scripts": scripts, "script": chosen})
            jobs.mark(job_id, "scripts", "done")
            self.emit("stage_update", "scripts", "done", {"chosen": chosen})

        # ── Stage 1b: Source photo ──────────────────────────────────────
        if jobs.is_done(job_id, "source_photo"):
            meta = jobs.load_job_meta(job_id)
            src = Path(meta.get("source_photo", job_d / "source.jpg"))
            self.emit("stage_update", "photo", "done", {"path": str(src)})
        else:
            self.emit("stage_update", "photo", "running")
            src = job_d / "source.jpg"
            meta = jobs.load_job_meta(job_id)
            reopen_photo = meta.pop("reopen_stage", None) == "source_photo"
            if reopen_photo:
                jobs.save_job_meta(job_id, meta)
            if (not src.exists()) or reopen_photo:
                candidates = []
                try:
                    candidates = photo.search_pinterest(
                        chosen.get("pinterest_searches", []),
                        chosen.get("photo_description", ""),
                        job_d,
                    )
                except Exception:
                    candidates = []
                if candidates:
                    self.emit("stage_update", "photo", "waiting", {
                        "candidates": candidates,
                        "photo_description": chosen.get("photo_description", "")
                    })
                    response = self.wait_for_response()
                    if response.get("skip"):
                        if not src.exists():
                            self.emit("stage_update", "photo", "waiting_upload", {})
                            self.wait_for_response()
                    else:
                        selected = candidates[int(response["choice"])]
                        download_url = selected.get("thumbnail") or selected.get("url")
                        try:
                            photo._download_image(download_url, src)
                        except Exception:
                            self.emit("stage_update", "photo", "waiting_upload", {
                                "message": "Pinterest blocked the download. Drop any photo and click Continue."
                            })
                            self.wait_for_response()
                else:
                    self.emit("stage_update", "photo", "waiting_upload", {
                        "message": "No Pinterest photos found. Drop your own source photo and click Continue."
                    })
                    self.wait_for_response()

            jobs.save_job_meta(job_id, {**jobs.load_job_meta(job_id), "source_photo": str(src)})
            jobs.mark(job_id, "source_photo", "done")
            self.emit("stage_update", "photo", "done", {"path": str(src)})

        # ── Stage 2: NinjaChat (manual) ─────────────────────────────────
        if jobs.is_done(job_id, "ninjachat"):
            meta = jobs.load_job_meta(job_id)
            ai_images = [Path(p) for p in meta.get("ai_images", []) if Path(p).exists()][:1]
            if not ai_images:
                ai_images = [p for p in (job_d / "image1.png", job_d / "image2.png") if p.exists()][:1]
            self.emit("stage_update", "ninjachat", "done", {"count": len(ai_images)})
        else:
            self.emit("stage_update", "ninjachat", "waiting", {
                "image_prompts": chosen.get("image_prompts", []),
                "source_photo": str(src),
                "job_id": job_id,
                "ai_slots": [1] if (job_d / "image1.png").exists() or (job_d / "image2.png").exists() else [],
                "has_recording": (job_d / "app_demo.mp4").exists(),
            })
            self.wait_for_response()
            ai_images = [p for p in (job_d / "image1.png", job_d / "image2.png") if p.exists()][:1]
            jobs.save_job_meta(job_id, {**jobs.load_job_meta(job_id), "ai_images": [str(p) for p in ai_images]})
            jobs.mark(job_id, "ninjachat", "done")
            self.emit("stage_update", "ninjachat", "done", {"count": len(ai_images)})

        # ── Script review ────────────────────────────────────────────────
        # Default contact = person from brief, capitalized. User edits in Review Script.
        person = brief.get("person", "").strip()
        contact = person.capitalize() if person else chosen.get("contact_name", "Contact")
        messages = chosen["messages"]
        ai_image_count = len(ai_images)

        if not jobs.is_done(job_id, "chat"):
            import time; time.sleep(1.5)  # let browser reconnect SSE after NinjaChat respond
            saved = jobs.load_job_meta(job_id).get("script") or {}
            contact = saved.get("contact_name") or contact
            messages = simulator.one_photo_messages(saved.get("messages") or messages)
            self.emit("stage_update", "script_review", "waiting", {
                "contact_name": contact,
                "messages": messages,
                "ai_image_count": ai_image_count,
            })
            response = self.wait_for_response()
            contact = response.get("contact_name", contact)
            messages = simulator.one_photo_messages(response.get("messages", messages))
            # Save updated script
            chosen["contact_name"] = contact
            chosen["messages"] = messages
            jobs.save_job_meta(job_id, {**jobs.load_job_meta(job_id), "script": chosen})

        # ── Stage 3: Chat simulator ──────────────────────────────────────
        if jobs.is_done(job_id, "chat"):
            meta = jobs.load_job_meta(job_id)
            chat_video = job_d / "chat.mp4"
            timings = meta.get("sfx_timings", [])
            self.emit("stage_update", "chat", "done")
        else:
            self.emit("stage_update", "chat", "running")
            loop = aio.new_event_loop()
            aio.set_event_loop(loop)
            try:
                chat_video, timings = loop.run_until_complete(simulator.record_chat(
                    job_d,
                    contact,
                    simulator.one_photo_messages(messages),
                    simulator.chat_image_paths(src, ai_images, messages),
                    speed=defaults["chat"]["playback_speed"],
                ))
            finally:
                loop.close()
            jobs.save_job_meta(job_id, {**jobs.load_job_meta(job_id), "sfx_timings": timings})
            jobs.mark(job_id, "chat", "done")
            self.emit("stage_update", "chat", "done")

        # ── Stage 4: Assembly ────────────────────────────────────────────
        if jobs.is_done(job_id, "assemble"):
            final = job_d / "post" / "final.mp4"
            self.emit("stage_update", "assembly", "done", {"video_path": str(final)})
        else:
            self.emit("stage_update", "assembly", "running")
            meta = jobs.load_job_meta(job_id)
            final = assemble.assemble(
                job_d,
                Path(meta["source_photo"]),
                [Path(p) for p in meta.get("ai_images", [])],
                chat_video,
                chosen["hook"],
                timings,
                defaults,
            )
            jobs.mark(job_id, "assemble", "done")
            self.emit("stage_update", "assembly", "done", {"video_path": str(final)})

        # ── Stage 5: Post package ────────────────────────────────────────
        if not jobs.is_done(job_id, "post"):
            self.emit("stage_update", "post", "running")
            meta = jobs.load_job_meta(job_id)
            final_script = meta.get("script") or chosen
            post.build_package(job_d, final_script, brief=meta.get("brief") or brief)
            jobs.save_job_meta(job_id, {**jobs.load_job_meta(job_id), "script": final_script})
            jobs.mark(job_id, "post", "done")

        captions_path = job_d / "post" / "captions.md"
        captions = captions_path.read_text() if captions_path.exists() else ""
        self.emit("stage_update", "complete", "done", {
            "video_path": str(final),
            "captions": captions,
            "job_id": job_id,
        })
