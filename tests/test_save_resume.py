"""Leave a job, come back later: progress must still be on disk."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path


class SaveResumeTest(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp())
        os.environ["DATA_DIR"] = str(self.td)
        import importlib
        import pipeline.jobs as jobs
        importlib.reload(jobs)
        self.jobs = jobs

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def _job_with_scripts(self):
        jobs = self.jobs
        job_id = jobs.new_job("Ran")
        scripts = [{
            "hook": "hey",
            "messages": [{"sender": "me", "text": "hi"}],
            "image_prompts": ["edit the pool"],
        }]
        jobs.save_job_meta(job_id, {
            "brief": {"created_by": "Ran", "person": "dad", "idea": "fake pool"},
            "scripts": scripts,
        })
        jobs.remember_event(job_id, {
            "type": "stage_update",
            "stage": "scripts",
            "status": "waiting",
            "data": {"scripts": scripts},
        })
        return job_id

    def test_picking_a_script_survives_leaving(self):
        jobs = self.jobs
        job_id = self._job_with_scripts()
        jobs.checkpoint_progress(job_id, {"choice": 0})
        self.assertTrue(jobs.is_done(job_id, "scripts"))
        meta = jobs.load_job_meta(job_id)
        self.assertEqual(meta["script"]["hook"], "hey")
        event = jobs.waiting_event(job_id, meta=meta)
        self.assertEqual(event["stage"], "photo")
        self.assertEqual(event["status"], "waiting_upload")

    def test_uploaded_photo_stays_on_photo_step_until_continue(self):
        jobs = self.jobs
        job_id = self._job_with_scripts()
        jobs.checkpoint_progress(job_id, {"choice": 0})
        (jobs.job_dir(job_id) / "source.jpg").write_bytes(b"photo")
        jobs.attach_uploaded_files(job_id, persist=True)
        self.assertFalse(jobs.is_done(job_id, "source_photo"))
        event = jobs.waiting_event(job_id)
        self.assertEqual(event["stage"], "photo")
        self.assertTrue(event["data"]["has_source_photo"])

    def test_continue_photo_saves_ninjachat_step(self):
        jobs = self.jobs
        job_id = self._job_with_scripts()
        jobs.checkpoint_progress(job_id, {"choice": 0})
        (jobs.job_dir(job_id) / "source.jpg").write_bytes(b"photo")
        jobs.checkpoint_progress(job_id, {"done": True})
        self.assertTrue(jobs.is_done(job_id, "source_photo"))
        event = jobs.waiting_event(job_id)
        self.assertEqual(event["stage"], "ninjachat")

    def test_ninjachat_upload_stays_until_continue(self):
        jobs = self.jobs
        job_id = self._job_with_scripts()
        jobs.checkpoint_progress(job_id, {"choice": 0})
        (jobs.job_dir(job_id) / "source.jpg").write_bytes(b"photo")
        jobs.checkpoint_progress(job_id, {"done": True})
        (jobs.job_dir(job_id) / "image1.png").write_bytes(b"ai")
        jobs.attach_uploaded_files(job_id, persist=True)
        self.assertFalse(jobs.is_done(job_id, "ninjachat"))
        event = jobs.waiting_event(job_id)
        self.assertEqual(event["stage"], "ninjachat")
        self.assertEqual(event["data"]["ai_slots"], [1])

    def test_script_review_text_survives_leaving(self):
        jobs = self.jobs
        job_id = self._job_with_scripts()
        jobs.checkpoint_progress(job_id, {"choice": 0})
        (jobs.job_dir(job_id) / "source.jpg").write_bytes(b"photo")
        jobs.checkpoint_progress(job_id, {"done": True})
        (jobs.job_dir(job_id) / "image1.png").write_bytes(b"ai")
        jobs.checkpoint_progress(job_id, {"done": True})
        jobs.save_script_draft(job_id, "Dad", [
            {"sender": "me", "text": "look at this"},
            {"sender": "them", "text": "what"},
        ])
        event = jobs.waiting_event(job_id)
        self.assertEqual(event["stage"], "script_review")
        self.assertEqual(event["data"]["contact_name"], "Dad")
        self.assertEqual(event["data"]["messages"][0]["text"], "look at this")
        meta = jobs.load_job_meta(job_id)
        self.assertEqual(meta["script"]["contact_name"], "Dad")

    def test_missing_last_event_rebuilds_from_files(self):
        jobs = self.jobs
        job_id = self._job_with_scripts()
        jobs.mark(job_id, "scripts", "done")
        jobs.save_job_meta(job_id, {
            **jobs.load_job_meta(job_id),
            "script": {"hook": "hey", "messages": [], "image_prompts": ["x"]},
        })
        collab = jobs.load_collab(job_id)
        collab["last_event"] = None
        jobs.save_collab(job_id, collab)
        event = jobs.waiting_event(job_id)
        self.assertEqual(event["stage"], "photo")


if __name__ == "__main__":
    unittest.main()
