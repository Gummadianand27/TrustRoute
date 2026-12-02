import hashlib
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx
from fastapi.testclient import TestClient

from trustroute.api import create_app
from trustroute.budget import Budget, BudgetExhausted, dollars
from trustroute.hosted import HostedSettings
from trustroute.providers import result
from trustroute.resilience import ResilientProvider, Settings


class HostedTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.outcomes = []
        self.approved = HostedSettings("approved/test", "Approved Test", "0.01")

    def transport(self, payload, timeout):
        self.calls.append(payload)
        status, body = self.outcomes.pop(0)
        return httpx.Response(status, json=body, request=httpx.Request("POST", "https://example.invalid"))

    def client(self, limit="0.03", approved=True):
        verifiers = {profile: hashlib.sha256(key.encode()).hexdigest() for profile, key in
                     [("public_support", "fake-public"), ("confidential_operations", "fake-private")]}
        app = create_app(
            lambda query, **kwargs: result("PRIVATE_LOCAL", "qwen", "slm"),
            verifiers=verifiers, hosted_settings=self.approved if approved else None,
            budgets={"public_support": limit}, hosted_transport=self.transport,
            hosted_resilience=ResilientProvider(Settings(), wait=lambda _: None, jitter=lambda *_: 0),
        )
        client = TestClient(app)
        self.addCleanup(client.close)
        return client

    def infer(self, client, key="fake-public"):
        return client.post("/v1/infer", headers={"X-API-Key": key},
                           json={"query": "PRIVATE_PROMPT", "strictness": 5})

    @staticmethod
    def completion(**extra):
        return {"provider": "Approved Test", "choices": [{"message": {"content": "Answer: 42"}}],
                **extra}

    def test_retry_uses_same_restrictions_and_reconciles(self):
        self.outcomes = [(429, {"error": "PRIVATE_ERROR"}),
                         (200, self.completion(usage={"cost": 0.002}))]
        client = self.client()
        response = self.infer(client)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"], "42")
        self.assertEqual(len(self.calls), 2)
        for payload in self.calls:
            self.assertEqual(payload["provider"], {
                "only": ["approved/test"], "order": ["approved/test"],
                "allow_fallbacks": False, "require_parameters": True,
            })
        metrics = client.app.state.metrics.snapshot()
        self.assertEqual(metrics["counts"]["budget_reservations"], 2)
        self.assertEqual(metrics["cost_usd"]["actual_hosted_usd"], dollars("0.002"))
        self.assertEqual(metrics["cost_usd"]["estimated_hosted_usd"], dollars("0.02"))

    def test_policy_and_budget_deny_before_transport(self):
        with self.assertRaises(ValueError):
            HostedSettings("*", "Any", "0.01")
        for client, key, status, code in [
            (self.client(approved=False), "fake-public", 403, "hosted_destination_unverified"),
            (self.client(), "fake-private", 403, "hosted_not_authorized"),
            (self.client(limit="0.009"), "fake-public", 429, "budget_exhausted"),
        ]:
            response = self.infer(client, key)
            self.assertEqual(response.status_code, status)
            self.assertIn(code, response.text)
        self.assertEqual(self.calls, [])

    def test_missing_cost_and_unapproved_response_retain_reservation(self):
        for body, reason in [
            (self.completion(), "hosted_usage_unavailable"),
            (dict(self.completion(), provider="Unapproved"), "hosted_destination_unverified"),
        ]:
            with self.subTest(reason=reason):
                self.outcomes = [(200, body)]
                client = self.client(limit="0.01")
                response = self.infer(client)
                self.assertEqual(response.json()["reason"], reason)
                self.assertEqual(self.infer(client).json()["error"], "budget_exhausted")
                self.assertIsNone(client.app.state.metrics.snapshot()["cost_usd"]["actual_hosted_usd"])
        self.assertEqual(len(self.calls), 2)

    def test_exhaustion_is_sanitized(self):
        for status, reason in [(429, "hosted_rate_limited"), (503, "hosted_provider_unavailable")]:
            self.outcomes = [(status, {"error": "PRIVATE_ERROR"})] * 3
            with self.assertLogs("trustroute.inference", "INFO") as logs:
                response = self.infer(self.client())
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["reason"], reason)
            for value in ("PRIVATE_", "fake-public"):
                self.assertNotIn(value, response.text + str(logs.output))

    def test_retry_requires_another_reservation(self):
        self.outcomes = [(503, {})]
        response = self.infer(self.client(limit="0.01"))
        self.assertEqual(response.json()["error"], "budget_exhausted")
        self.assertEqual(len(self.calls), 1)

    def test_concurrent_reservations_cannot_overspend(self):
        ledger = Budget({"public_support": "0.01"})
        barrier = Barrier(2)

        def reserve():
            barrier.wait(timeout=2)
            try:
                ledger.reserve("public_support", dollars("0.01"))
                return True
            except BudgetExhausted:
                return False

        with ThreadPoolExecutor(2) as executor:
            attempts = [executor.submit(reserve) for _ in range(2)]
            self.assertEqual(sorted(task.result() for task in attempts), [False, True])
