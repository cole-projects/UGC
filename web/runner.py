"""
Pipeline runner that executes stages in a background thread and
communicates with the web UI via an event queue (SSE) and a
response queue (browser -> pipeline).
"""
import asyncio
import json
import threading
import time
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
            trace = traceback.format_exc()
            stage = (self.current_event or {}).get("stage") or "pipeline"
            message = str(e) or e.__class__.__name__
            print(f"[job {self.job_id}] FAILED at {stage}: {message}\n{trace}", flush=True)
            try:
                from pipeline import jobs
                meta = jobs.load_job_meta(self.job_id)
                if meta.get("brief"):
                    meta["last_error"] = {
                        "message": message,
                        "stage": stage,
                        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    }
                    jobs.save_job_meta(self.job_id, meta)
            except Exception as save_err:
                print(f"[job {self.job_id}] could not save the error: {save_err}", flush=True)
            self.emit("error", stage, "error", {"message": message, "retryable": True, "trace": trace})
        finally:
            self.done()

    def _pipeline(self, brief: dict):
        import sys
        sys.path.insert(0, str(ROOT))
        from pipeline import config as cfg, jobs, draft, simulator, assemble, post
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
                    chosen["messages"] = []
                    chosen.pop("contact_name", None)
                else:
                    self.emit("stage_update", "scripts", "running")
                    scripts = draft.draft_scripts(brief["format"], brief["person"], brief["idea"])
                    jobs.save_job_meta(job_id, {**jobs.load_job_meta(job_id), "scripts": scripts})
                    self.emit("stage_update", "scripts", "waiting", {"scripts": scripts})
                    response = self.wait_for_response()
                    chosen = scripts[int(response["choice"])]
                    chosen = draft._force_one_photo(chosen)
                    chosen["messages"] = []
                    chosen.pop("contact_name", None)
                jobs.save_job_meta(job_id, {
                    **jobs.load_job_meta(job_id),
                    "script": chosen,
                    "contact_from_script": False,
                })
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
            chosen["messages"] = []
            chosen.pop("contact_name", None)

            jobs.save_job_meta(job_id, {
                **jobs.load_job_meta(job_id),
                "brief": brief,
                "scripts": scripts,
                "script": chosen,
                "contact_from_script": False,
            })
            jobs.mark(job_id, "scripts", "done")
            self.emit("stage_update", "scripts", "done", {"chosen": chosen})

        # ── Stage 1b: Source photo ──────────────────────────────────────
        src = job_d / "source.jpg"
        meta = jobs.load_job_meta(job_id)
        reopen_photo = meta.pop("reopen_stage", None) == "source_photo"
        if reopen_photo:
            jobs.save_job_meta(job_id, meta)
        if jobs.is_done(job_id, "source_photo") and src.exists() and not reopen_photo:
            src = Path(meta.get("source_photo", src))
            self.emit("stage_update", "photo", "done", {"path": str(src)})
        else:
            self.emit("stage_update", "photo", "waiting_upload", {
                "message": "Drop the source photo you'll edit in NinjaChat, then click Continue."
            })
            while True:
                self.wait_for_response()
                if src.exists():
                    break
                self.emit("stage_update", "photo", "waiting_upload", {
                    "message": "Drop a photo first, then click Continue."
                })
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
        # Chat first, then contact name+emoji from that chat. User can still edit.
        messages = chosen.get("messages") or []
        ai_image_count = len(ai_images)

        if not jobs.is_done(job_id, "chat"):
            last = (jobs.load_collab(job_id).get("last_event") or {}).get("stage")
            if last != "script_review":
                import time; time.sleep(1.5)  # let browser reconnect SSE after NinjaChat respond
            meta_now = jobs.load_job_meta(job_id)
            saved = meta_now.get("script") or chosen
            prank_img = ai_images[0] if ai_images else None
            fp = draft.image_fingerprint(prank_img)
            needs_script = bool(prank_img and fp) and (
                fp != meta_now.get("script_grounded_image") or not (saved.get("messages") or [])
            )
            script_just_written = False
            if needs_script:
                self.emit("stage_update", "script_review", "running", {
                    "message": "Writing the full script from your NinjaChat photo..."
                })
                try:
                    saved = draft.rewrite_script_from_image(
                        saved,
                        prank_img,
                        src if src.exists() else None,
                        brief,
                    )
                    chosen = saved
                    jobs.save_job_meta(job_id, {
                        **jobs.load_job_meta(job_id),
                        "script": chosen,
                        "script_grounded_image": fp,
                        "contact_from_script": False,
                    })
                    script_just_written = True
                except Exception as e:
                    saved = jobs.load_job_meta(job_id).get("script") or chosen
                    if not (saved.get("messages") or []):
                        self.emit("error", "pipeline", "error", {
                            "message": f"Could not write the script from the photo: {e}"
                        })
                        return
            needs_contact = bool(saved.get("messages")) and (
                script_just_written or not (saved.get("contact_name") or "").strip()
            )
            if needs_contact:
                self.emit("stage_update", "script_review", "running", {
                    "message": "Naming the contact from this script..."
                })
                try:
                    saved["contact_name"] = draft.generate_contact_name(saved, brief)
                    chosen = saved
                    jobs.save_job_meta(job_id, {
                        **jobs.load_job_meta(job_id),
                        "script": chosen,
                        "contact_from_script": True,
                    })
                except Exception as e:
                    self.emit("error", "pipeline", "error", {
                        "message": f"Could not invent a contact name from the script: {e}"
                    })
                    return
            contact = (saved.get("contact_name") or "").strip() or "Contact"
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
        chat_video = job_d / "chat.mp4"
        timings = jobs.load_job_meta(job_id).get("sfx_timings", [])
        if jobs.is_done(job_id, "chat") or (chat_video.exists() and chat_video.stat().st_size > 0):
            jobs.mark(job_id, "chat", "done")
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
        final = job_d / "post" / "final.mp4"
        if jobs.is_done(job_id, "assemble") or (final.exists() and final.stat().st_size > 0):
            jobs.mark(job_id, "assemble", "done")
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
        captions_path = job_d / "post" / "captions.md"
        if not jobs.is_done(job_id, "post"):
            if captions_path.exists():
                jobs.mark(job_id, "post", "done")
            else:
                self.emit("stage_update", "post", "running")
                meta = jobs.load_job_meta(job_id)
                final_script = meta.get("script") or chosen
                post.build_package(job_d, final_script, brief=meta.get("brief") or brief)
                jobs.save_job_meta(job_id, {**jobs.load_job_meta(job_id), "script": final_script})
                jobs.mark(job_id, "post", "done")

        captions_path = job_d / "post" / "captions.md"
        captions = captions_path.read_text() if captions_path.exists() else ""
        from pipeline import streak as streak_mod
        meta_final = jobs.load_job_meta(job_id)
        created_by = jobs.creator_name(job_id, (meta_final.get("brief") or brief or {}))
        streak_info = streak_mod.credit_ran_video(job_id, created_by)
        self.emit("stage_update", "complete", "done", {
            "video_path": str(final),
            "captions": captions,
            "job_id": job_id,
            "created_by": created_by,
            "streak": streak_info,
            # Only the live first landing on ready should boom / show streak.
            "celebrate": True,
        })
