"""Per-process admission and per-profile token buckets."""
import asyncio
from dataclasses import dataclass
from math import isfinite
from time import monotonic
from threading import Event

from anyio import CapacityLimiter, fail_after, to_thread


@dataclass(frozen=True)
class WorkloadSettings:
    concurrent: int = 2
    waiting: int = 4
    queue_seconds: float = 5
    rate_per_minute: float = 60
    burst: int = 10

    def __post_init__(self):
        for value, minimum in ((self.concurrent, 1), (self.waiting, 0), (self.burst, 1)):
            if type(value) is not int or value < minimum:
                raise ValueError("Invalid workload capacity")
        for value in (self.queue_seconds, self.rate_per_minute):
            if not isfinite(value) or value <= 0:
                raise ValueError("Invalid workload duration or rate")


class AdmissionError(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


class InferenceCancelled(Exception):
    pass


class Cancellation(Event):
    def check(self):
        if self.is_set():
            raise InferenceCancelled()


class Workload:
    def __init__(self, settings, profiles, clock=monotonic):
        self.settings, self.clock = settings, clock
        self.buckets = {profile: (settings.burst, clock()) for profile in profiles}
        self.slots = asyncio.Semaphore(settings.concurrent)
        self.workers = CapacityLimiter(settings.concurrent)
        self.active = self.waiting = 0

    def charge(self, profile):
        # Called on the application event loop, with no suspension in this update.
        now = self.clock()
        tokens, previous = self.buckets[profile]
        tokens = min(self.settings.burst,
                     tokens + (now - previous) * self.settings.rate_per_minute / 60)
        allowed = tokens >= 1
        self.buckets[profile] = (tokens - int(allowed), now)
        return allowed

    async def run(self, operation, deadline, event, cancellation):
        started = self.clock()
        event["queue_wait_ms"] = 0.0
        remaining = deadline - started
        if remaining <= 0:
            raise AdmissionError(504, "admission_deadline")
        if self.slots.locked():
            if self.waiting >= self.settings.waiting:
                raise AdmissionError(503, "queue_saturated")
            self.waiting += 1
            try:
                with fail_after(min(remaining, self.settings.queue_seconds)):
                    await self.slots.acquire()
            except TimeoutError:
                if remaining <= self.settings.queue_seconds or self.clock() >= deadline:
                    raise AdmissionError(504, "admission_deadline") from None
                raise AdmissionError(503, "queue_wait_expired") from None
            finally:
                self.waiting -= 1
                event["queue_wait_ms"] = (self.clock() - started) * 1000
        else:
            await self.slots.acquire()
        if self.clock() >= deadline:
            self.slots.release()
            raise AdmissionError(504, "admission_deadline")
        self.active += 1

        async def work():
            try:
                return await to_thread.run_sync(operation, limiter=self.workers)
            finally:
                self.active -= 1
                self.slots.release()

        # The task owns capacity until the synchronous operation actually returns.
        task = asyncio.create_task(work())
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            cancellation.set()
            def consume_result(done):
                if not done.cancelled():
                    done.exception()

            task.add_done_callback(consume_result)
            raise
