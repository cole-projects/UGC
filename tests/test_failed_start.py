"""A failed first step must keep the idea, show the error, and not re-run on its own."""
import importlib
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


class FailedStartTest(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp())
        os.environ["DATA_DIR"] = str(self.td)
        os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
        import pipeline.jobs as jobs
        importlib.reload(jobs)
        self.jobs = jobs
        import web.app as app_mod
        importlib.reload(app_mod)
        self.app_mod = app_mod
        from fastapi.testclient import TestClient
        # Entered as a context manager so its event loop stays open for the runner thread.
        self._client_cm = TestClient(app_mod.app)
        self.client = self._client_cm.__enter__()

    def tearDown(self):
        self._client_cm.__exit__(None, None, None)
        shutil.rmtree(self.td, ignore_errors=True)

    def _wait_dead(self, job_id, timeout=5.0):
        end = time.time() + timeout
        while time.time() < end:
            if self.app_mod._get_runner(job_id) is None:
                return
            time.sleep(0.05)
        self.fail("runner never finished")

    def test_failed_draft_keeps_idea_and_waits_for_retry(self):
        calls = []

        def boom(*args, **kwargs):
            calls.append(args)
            raise RuntimeError("Claude is overloaded")

        with mock.patch("pipeline.draft.draft_scripts", side_effect=boom):
            res = self.client.post("/api/jobs", json={
                "person": "my mom", "idea": "giant snake in the yard", "created_by": "Ran",
            })
            self.assertEqual(res.status_code, 200)
            job_id = res.json()["job_id"]
            self._wait_dead(job_id)

            meta = self.jobs.load_job_meta(job_id)
            self.assertEqual(meta["brief"]["idea"], "giant snake in the yard")
            self.assertEqual(meta["last_error"]["message"], "Claude is overloaded")
            self.assertEqual(len(calls), 1)

            # The job is listed and reopenable, showing the error.
            ids = [j["job_id"] for j in self.client.get("/api/jobs").json()]
            self.assertIn(job_id, ids)
            state = self.client.get(f"/api/jobs/{job_id}/state").json()
            self.assertEqual(state["last_event"]["type"], "error")
            self.assertTrue(state["last_event"]["data"]["retryable"])

            # Page reconnects must not re-run (and re-bill) the failed step.
            for _ in range(3):
                r = self.client.post(f"/api/jobs/{job_id}/resume")
                self.assertFalse(r.json()["ok"])
            time.sleep(0.2)
            self.assertEqual(len(calls), 1)

            # Try again does re-run it, with the saved idea.
            r = self.client.post(f"/api/jobs/{job_id}/resume", json={"retry": True})
            self.assertTrue(r.json()["ok"])
            self._wait_dead(job_id)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[-1][2], "giant snake in the yard")

    def test_unsaved_job_resume_is_gone(self):
        job_id = self.jobs.new_job("Ran")  # folder without meta.json, like tonight's lost jobs
        r = self.client.post(f"/api/jobs/{job_id}/resume")
        self.assertEqual(r.status_code, 410)
        self.assertIsNone(self.app_mod._get_runner(job_id))


class DeclinedIdeaTest(unittest.TestCase):
    def test_decline_shows_reason_and_says_reword(self):
        from pipeline import draft

        reply = mock.Mock()
        reply.content = [mock.Mock(text="That idea breaks the content rules. I can't build that one out.\n\nTry this instead...")]
        reply.stop_reason = "end_turn"
        client = mock.Mock()
        client.messages.create.return_value = reply
        os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
        with mock.patch("pipeline.draft.anthropic.Anthropic", return_value=client):
            with self.assertRaises(RuntimeError) as ctx:
                draft.draft_scripts("home_project", "Mom", "some idea")
        msg = str(ctx.exception)
        self.assertIn("wouldn't write this idea", msg)
        self.assertIn("That idea breaks the content rules.", msg)
        self.assertIn("Reword the idea", msg)
        self.assertEqual(client.messages.create.call_count, 2)

    def test_fake_emergencies_are_allowed(self):
        from pipeline import draft
        self.assertNotIn("No fake emergencies", draft.CONTENT_RULES)
        script = {"hook": "SWAT police outside, I'm injured at the hospital, fire truck and ambulance here",
                  "image_prompts": []}
        self.assertEqual(draft.check_content_rules(script), [])


class ParseModelJsonTest(unittest.TestCase):
    def test_tolerates_fences_and_chatter(self):
        from pipeline.draft import _parse_model_json
        self.assertEqual(_parse_model_json('[{"a": 1}]'), [{"a": 1}])
        self.assertEqual(_parse_model_json('```json\n[{"a": 1}]\n```'), [{"a": 1}])
        self.assertEqual(_parse_model_json('Here are 3 ideas:\n[{"a": 1}]\nHope that helps!'), [{"a": 1}])
        with self.assertRaises(ValueError):
            _parse_model_json("I can't help with that prank.")
        with self.assertRaises(ValueError):
            _parse_model_json('[{"a": 1}, {"b":')


if __name__ == "__main__":
    unittest.main()
