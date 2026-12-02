import unittest

import httpx

from trustroute.resilience import Failure, ResilientProvider, Settings


class ResilienceTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.waits = []
        self.calls = []
        self.checks = 0
        self.event = dict(retry_count=0, timeout_count=0, breaker_transitions=[])
        self.provider = ResilientProvider(
            Settings(threshold=4), lambda: self.now, self.wait, lambda low, high: high
        )

    def wait(self, seconds):
        self.waits.append(seconds)
        self.now += seconds

    def run_calls(self, outcomes, deadline=60):
        outcomes = iter(outcomes)

        def authorize():
            self.checks += 1

        def attempt(timeout):
            self.calls.append(timeout)
            outcome = next(outcomes)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        return self.provider.invoke(attempt, authorize, deadline, self.event)

    @staticmethod
    def http_error(status, **headers):
        request = httpx.Request("POST", "http://localhost")
        return httpx.HTTPStatusError("private body", request=request,
                                     response=httpx.Response(status, headers=headers))

    def test_success_and_transient_recovery(self):
        self.assertEqual(self.run_calls(["ok"]), "ok")
        self.assertEqual(self.calls, [20])
        self.assertEqual(self.run_calls([self.http_error(503), "recovered"]), "recovered")
        self.assertEqual(self.waits, [0.25])
        self.assertEqual(self.checks, 3)

    def test_timeout_exhaustion_and_permanent_error(self):
        with self.assertRaisesRegex(Failure, "^timeout$"):
            self.run_calls([TimeoutError("private")] * 3)
        self.assertEqual(self.event["timeout_count"], 3)
        self.assertEqual(self.event["retry_count"], 2)
        with self.assertRaisesRegex(Failure, "^permanent_upstream$"):
            self.run_calls([self.http_error(400)])
        self.assertEqual(len(self.calls), 4)

    def test_rate_limit_and_deadline(self):
        self.assertEqual(self.run_calls([self.http_error(429, **{"Retry-After": "2"}), "ok"]), "ok")
        self.assertEqual(self.waits, [2])
        with self.assertRaisesRegex(Failure, "^deadline_exceeded$"):
            self.run_calls([self.http_error(429, **{"Retry-After": "3"})], deadline=4)
        with self.assertRaisesRegex(Failure, "^deadline_exceeded$"):
            self.run_calls([], deadline=2)
        self.assertEqual(self.calls, [20, 20, 2])

    def test_breaker_opens_and_recovers(self):
        for attempts in (3, 1):
            with self.assertRaisesRegex(Failure, "^temporary_upstream$"):
                self.run_calls([self.http_error(503)] * attempts)
        with self.assertRaisesRegex(Failure, "^circuit_open$"):
            self.run_calls([])
        self.assertEqual(len(self.calls), 4)
        self.now += 30
        self.assertEqual(self.run_calls(["probe ok"]), "probe ok")
        self.assertEqual(self.event["breaker_transitions"], ["open", "half_open", "closed"])
