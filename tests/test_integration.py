"""Cross-component checks through the public ASGI interface."""
import hashlib
import unittest

import httpx
from fastapi.testclient import TestClient

from trustroute.api import create_app
from trustroute.hosted import HostedSettings
from trustroute.providers import result
from trustroute.resilience import ResilientProvider, Settings


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.samples = []
        self.hosted = []
        self.advance_sample = 0
        self.fail_hosted = True
        key = hashlib.sha256(b"fake-public").hexdigest()
        local = ResilientProvider(Settings(deadline=5), clock=lambda: self.now)
        hosted = ResilientProvider(Settings(threshold=1, cooldown=2),
                                   clock=lambda: self.now)
        self.app = create_app(
            self.local, verifiers={"public_support": key}, resilience=local,
            hosted_settings=HostedSettings("approved/test", "Approved Test", "0.01"),
            budgets={"public_support": "0.02"}, hosted_transport=self.transport,
            hosted_resilience=hosted,
        )
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

    def local(self, query, sample=0, *, timeout):
        self.samples.append((sample, timeout))
        self.now += self.advance_sample
        answer = "Answer: 42" if query == "ACCEPT_PROMPT" else f"Answer: REJECTED_{sample}"
        return result(answer, "qwen", "slm")

    def transport(self, payload, timeout):
        self.hosted.append(payload["provider"])
        if self.fail_hosted:
            raise httpx.ReadTimeout("PRIVATE_UPSTREAM_BODY")
        return httpx.Response(
            200, request=httpx.Request("POST", "https://example.invalid"),
            json={"provider": "Approved Test", "usage": {"cost": 0.002},
                  "choices": [{"message": {"content": "Answer: HOSTED_ANSWER"}}]},
        )

    def infer(self, query="PRIVATE_PROMPT", key="fake-public"):
        headers = {"X-API-Key": key} if key else {}
        response = self.client.post("/v1/infer", headers=headers, json={"query": query})
        self.assertEqual(response.json()["request_id"], response.headers["X-Request-ID"])
        return response

    def test_auth_local_timeout_breaker_and_budget_recovery(self):
        with self.assertLogs("trustroute.inference", "INFO") as logs:
            self.assertEqual(self.infer(key=None).status_code, 401)
            self.assertEqual((self.samples, self.hosted), ([], []))
            local = self.infer("ACCEPT_PROMPT")
            self.assertEqual(local.json()["answer"], "42")
            self.assertEqual([sample for sample, _ in self.samples], [0, 1, 2])
            timed_out = self.infer()
            self.assertEqual(timed_out.status_code, 504)
            self.assertEqual(timed_out.json()["reason"], "hosted_timeout")
            self.assertNotIn("REJECTED_", timed_out.text)
            self.assertEqual(self.infer().json()["reason"], "hosted_provider_unavailable")
            self.assertEqual(len(self.hosted), 1)
            self.now += 2
            self.fail_hosted = False
            self.assertEqual(self.infer().json()["answer"], "HOSTED_ANSWER")
            self.assertEqual(self.infer().json()["error"], "budget_exhausted")
        self.assertEqual(len(self.hosted), 2)
        self.assertTrue(all(p["only"] == ["approved/test"] and not p["allow_fallbacks"]
                            for p in self.hosted))
        metrics = self.app.state.metrics.snapshot()
        self.assertEqual(metrics["counts"]["budget_reservations"], 2)
        self.assertEqual(metrics["counts"]["budget_denials"], 1)
        self.assertEqual(metrics["active_inference"], 0)
        for sentinel in ("PRIVATE_", "ACCEPT_PROMPT", "REJECTED_", "HOSTED_ANSWER", "fake-public"):
            self.assertNotIn(sentinel, str(logs.output))

    def test_deadline_during_sampling_prevents_next_sample_and_escalation(self):
        self.advance_sample = 3
        response = self.infer()
        self.assertEqual(response.status_code, 504)
        self.assertEqual(self.samples, [(0, 5), (1, 2)])
        self.assertEqual(self.hosted, [])
        self.assertEqual(self.app.state.metrics.snapshot()["active_inference"], 0)
