"""Single retry owner for a synchronous provider."""
from dataclasses import dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime
from math import isfinite
from random import uniform
from threading import Lock
from time import monotonic, sleep, time

import httpx

from .budget import BudgetExhausted
from .workload import InferenceCancelled


@dataclass(frozen=True)
class Settings:
    timeout: float = 20
    deadline: float = 60
    attempts: int = 3
    threshold: int = 3
    cooldown: float = 30

    def __post_init__(self):
        if any(not isfinite(value) or value <= 0
               for value in (self.timeout, self.deadline, self.cooldown)):
            raise ValueError("Resilience durations must be positive and finite")
        if type(self.attempts) is not int or not 1 <= self.attempts <= 10:
            raise ValueError("Attempts must be an integer between 1 and 10")
        if type(self.threshold) is not int or self.threshold < 1:
            raise ValueError("Breaker threshold must be a positive integer")


class Failure(Exception):
    def __init__(self, category, transient=False, retry_after=0):
        super().__init__(category)
        self.category = category
        self.transient = transient
        self.retry_after = retry_after


def retry_delay(value):
    if not value:
        return 0
    try:
        if value.isascii() and value.isdecimal():
            return int(value)
        date = parsedate_to_datetime(value)
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return max(0, date.timestamp() - time())
    except (ValueError, TypeError, OverflowError):
        return 0


def classify(exc):
    if isinstance(exc, Failure):
        return exc
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return Failure("timeout", True)
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status == 429 or 500 <= status < 600:
            return Failure("throttled" if status == 429 else "temporary_upstream", True,
                           retry_delay(exc.response.headers.get("Retry-After")))
        if status == 404:
            return Failure("local_model_unavailable")
        if 400 <= status < 500:
            return Failure("permanent_upstream")
    if isinstance(exc, httpx.ConnectError):
        return Failure("local_model_unavailable", True)
    return Failure("unexpected_provider")


class ResilientProvider:
    def __init__(self, settings, clock=monotonic, wait=sleep, jitter=uniform):
        self.settings = settings
        self.clock, self.wait, self.jitter = clock, wait, jitter
        self.lock = Lock()
        self.state, self.failures, self.until, self.generation = "closed", 0, 0, 0

    def transition(self, state, event):
        self.state = state
        self.generation += 1
        event["breaker_transitions"].append(state)

    def invoke(self, attempt, authorize, deadline, event, cancellation=None):
        for index in range(self.settings.attempts):
            if cancellation is not None:
                cancellation.check()
            authorize()
            with self.lock:
                remaining = deadline - self.clock()
                if remaining <= 0:
                    raise Failure("deadline_exceeded")
                if self.state == "half_open" or (
                    self.state == "open" and self.clock() < self.until
                ):
                    raise Failure("circuit_open")
                if self.state == "open":
                    self.transition("half_open", event)
                probe = self.state == "half_open"
                generation = self.generation
            if index:
                event["retry_count"] += 1
            try:
                result = attempt(min(remaining, self.settings.timeout))
                if self.clock() >= deadline:
                    raise Failure("deadline_exceeded")
            except (BudgetExhausted, InferenceCancelled):
                with self.lock:
                    if probe and generation == self.generation:
                        self.transition("open", event)
                raise
            except Exception as exc:
                failure = classify(exc)
                event["timeout_count"] += failure.category == "timeout"
                event["provider_failure"] = failure.category
                with self.lock:
                    if generation == self.generation:
                        self.failures = self.failures + 1 if failure.transient else 0
                        if failure.transient and (probe or self.failures >= self.settings.threshold):
                            self.until = self.clock() + self.settings.cooldown
                            self.transition("open", event)
                        elif probe:
                            self.transition("closed", event)
                    opened = self.state != "closed"
                if not failure.transient or opened or index + 1 == self.settings.attempts:
                    raise failure from None
                delay = max(failure.retry_after, self.jitter(0, min(2, 0.25 * 2 ** index)))
                if delay >= deadline - self.clock():
                    raise Failure("deadline_exceeded") from None
                if cancellation is None:
                    self.wait(delay)
                elif cancellation.wait(delay):
                    cancellation.check()
            else:
                with self.lock:
                    if generation == self.generation:
                        self.failures = 0
                        if probe:
                            self.transition("closed", event)
                return result
