"""Broadcast live job events to every open browser tab."""
import asyncio
from collections import defaultdict


class JobHub:
    def __init__(self):
        self._subs: dict[str, list[asyncio.Queue]] = defaultdict(list)
        self.loop = None

    def subscribe(self, job_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subs[job_id].append(q)
        try:
            self.loop = asyncio.get_running_loop()
        except RuntimeError:
            pass
        return q

    def unsubscribe(self, job_id: str, q: asyncio.Queue):
        subs = self._subs.get(job_id, [])
        if q in subs:
            subs.remove(q)

    def broadcast(self, job_id: str, event: dict):
        def _put():
            for q in list(self._subs.get(job_id) or []):
                try:
                    q.put_nowait(event)
                except Exception:
                    pass

        try:
            asyncio.get_running_loop()
            _put()
        except RuntimeError:
            if self.loop:
                self.loop.call_soon_threadsafe(_put)


hub = JobHub()
