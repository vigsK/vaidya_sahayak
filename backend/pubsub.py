"""The live events behind every open page. A page's WebSocket listens on one key of one feed, and
whatever is published to that key is queued for it.

State is in-process only. This module imports nothing from the project, so domain code
(caregiver.py) can publish without importing live_calls.py.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager


class Feed:
    def __init__(self) -> None:
        self._queues: dict[str, set[asyncio.Queue]] = {}

    def publish(self, key: str, event: dict) -> None:
        for queue in list(self._queues.get(key, ())):
            queue.put_nowait(event)

    @contextmanager
    def listen(self, key: str) -> Iterator[asyncio.Queue]:
        """A queue of everything published to `key` for as long as the block runs."""
        queue: asyncio.Queue = asyncio.Queue()
        self._queues.setdefault(key, set()).add(queue)
        try:
            yield queue
        finally:
            listening = self._queues[key]
            listening.discard(queue)
            if not listening:
                del self._queues[key]


OPERATORS = "all"  # every operator dashboard hears everything, so their feed has one key

patients = Feed()     # by patient id: the patient's chat window
operators = Feed()    # by OPERATORS
# By patient id: a caregiver looks after one patient, and the events are about that patient (a new
# alert, a call starting or ending). The page refetches its view on each one, so they carry little.
families = Feed()
doctors = Feed()      # by doctor id: the doctor's dashboard
escalations = Feed()  # by escalation id: the doctor's call page
