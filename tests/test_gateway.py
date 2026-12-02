import hashlib
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from trustroute.api import create_app


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.available = True
        self.provider_fails = False
        self.verifiers = {
            name: hashlib.sha256(key.encode()).hexdigest()
            for name, key in [("public_support", "fake-public"),
                              ("confidential_operations", "fake-confidential")]
        }
        self.client = TestClient(
            create_app(self.local, lambda: self.available, verifiers=self.verifiers),
            headers={"X-API-Key": "fake-public"},
        )
        self.addCleanup(self.client.close)

    def local(self, query, sample=0, *, timeout):
        self.calls.append(sample)
        if self.provider_fails:
            raise RuntimeError("PRIVATE_UPSTREAM_PAYLOAD")
        return self.result("42", "qwen", "slm")

    @staticmethod
    def result(answer, model, tier):
        return dict(answer=f"Answer: {answer}", model=model, tier=tier,
                    cost_usd=0, latency_s=1000, server_s=0)

    def test_success_and_strictness_boundaries(self):
        for level, answer, model, tier, reason, calls in [
            (0, "42", "qwen", "slm", "", [0]),
            (4, "42", "qwen", "slm", "", [0, 1, 2]),
        ]:
            with self.subTest(level=level):
                self.calls.clear()
                response = self.client.post("/v1/infer", json={"query": "question", "strictness": level})
                self.assertEqual(response.status_code, 200)
                payload = response.json()
                elapsed = payload.pop("latency_ms")
                self.assertIsInstance(elapsed, float)
                self.assertGreaterEqual(elapsed, 0)
                self.assertLess(elapsed, 1000000)
                self.assertEqual(payload, dict(
                    request_id=response.headers["X-Request-ID"], answer=answer, model=model,
                    tier=tier, escalated=bool(reason), reason=reason,
                ))
                self.assertEqual(self.calls, calls)

    def test_invalid_requests_do_not_echo_input(self):
        for body in [
            {"query": " "}, {"query": "x" * 4097}, {},
            *({"query": "PRIVATE_QUERY", "strictness": value}
              for value in (-1, 6, True, "4", 4.0)),
        ]:
            with self.subTest(fields=list(body)):
                response = self.client.post("/v1/infer", json=body)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json(), {
                    "error": "invalid_request", "request_id": response.headers["X-Request-ID"],
                })
        malformed = self.client.post("/v1/infer", content='{"query":"PRIVATE_QUERY"',
                                     headers={"Content-Type": "application/json"})
        self.assertEqual(malformed.status_code, 422)
        self.assertNotIn("PRIVATE_QUERY", malformed.text)
        self.assertEqual(self.calls, [])

    def test_provider_failure_is_sanitized(self):
        self.provider_fails = True
        response = self.client.post("/v1/infer", json={"query": "PRIVATE_QUERY"})
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json(), {
            "error": "inference_failed", "request_id": response.headers["X-Request-ID"],
        })
        self.assertEqual(self.calls, [0])

    def test_health(self):
        self.assertEqual(self.client.get("/health/live").json(), {"status": "live"})
        self.assertEqual(self.client.get("/health/ready").json(), {"status": "ready"})
        self.available = False
        self.assertEqual(self.client.get("/health/ready").status_code, 503)
        self.assertEqual(self.client.get("/health/live").status_code, 200)
        self.assertEqual(self.calls, [])


    def test_missing_invalid_unknown_and_ambiguous_keys(self):
        for key, extra in [
            (None, {}),
            ("fake-invalid", {}),
            ("fake-orphan", {"missing_profile": hashlib.sha256(b"fake-orphan").hexdigest()}),
            ("fake-public", {"confidential_operations": self.verifiers["public_support"]}),
        ]:
            with self.subTest(key=key), TestClient(create_app(
                self.local, verifiers=self.verifiers | extra
            )) as client:
                response = client.post("/v1/infer", json={"query": "PRIVATE_QUERY"},
                                       headers={"X-API-Key": key} if key else {})
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json(), {
                    "error": "unauthorized", "request_id": response.headers["X-Request-ID"],
                })
        self.assertEqual(self.calls, [])

    def test_confidential_local_acceptance(self):
        response = self.client.post("/v1/infer", json={"query": "PRIVATE_QUERY"},
                                    headers={"X-API-Key": "fake-confidential"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"], "42")
        self.assertEqual(self.calls, [0, 1, 2])

    def test_policy_blocks_hosted_calls_and_sanitizes_response(self):
        def disagree(query, sample=0, *, timeout):
            return self.result(f"REJECTED_ANSWER_{sample}", "qwen", "slm")

        with patch("trustroute.providers.httpx.post") as outbound, patch(
            "logging.Logger._log"
        ) as log, TestClient(create_app(disagree, verifiers=self.verifiers)) as client:
            for key, reason in [
                ("fake-confidential", "hosted_not_authorized"),
                ("fake-public", "hosted_destination_unverified"),
            ]:
                response = client.post("/v1/infer", json={"query": "PRIVATE_QUERY"},
                                       headers={"X-API-Key": key})
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.json(), {
                    "error": "policy_blocked", "reason": reason,
                    "request_id": response.headers["X-Request-ID"],
                })
                for secret in (key, "PRIVATE_QUERY", "REJECTED_ANSWER"):
                    self.assertNotIn(secret, repr(log.call_args_list))
            outbound.assert_not_called()

    def test_body_limit_precedes_json_parsing(self):
        with TestClient(create_app(self.local, verifiers=self.verifiers, max_body_bytes=32)) as client:
            response = client.post(
                "/v1/infer", content=iter([b"not JSON" * 3, b"x" * 16]),
                headers={"X-API-Key": "fake-public", "Content-Type": "application/json"},
            )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json()["error"], "body_too_large")
        self.assertEqual(self.calls, [])

    def test_telemetry_is_safe_and_bounded(self):
        import json
        from trustroute.telemetry import COUNTERS

        def local(query, sample=0, *, timeout):
            if query == "PRIVATE_TIMEOUT":
                raise TimeoutError("PRIVATE_UPSTREAM_BODY")
            return self.result("PRIVATE_ANSWER", "PRIVATE_MODEL", "slm")

        from trustroute.resilience import ResilientProvider, Settings
        resilience = ResilientProvider(Settings(threshold=4), wait=lambda seconds: None)
        app = create_app(local, verifiers=self.verifiers, resilience=resilience)
        with TestClient(app) as client, self.assertLogs("trustroute.inference", "INFO") as logs, patch(
            "trustroute.api.perf_counter", side_effect=[10, 10.025, 10.05, 20, 20.01, 30, 30.02, 40, 40.03]
        ):
            responses = [
                client.post("/v1/infer", json={"query": "PRIVATE_PROMPT"},
                            headers={"X-API-Key": "fake-public"}),
                client.post("/v1/infer", json={"query": "PRIVATE_PROMPT"}),
                client.post("/v1/infer", json={"query": "PRIVATE_TIMEOUT"},
                            headers={"X-API-Key": "fake-public"}),
                client.post("/v1/infer", json={"query": "PRIVATE_PROMPT", "strictness": 5},
                            headers={"X-API-Key": "fake-confidential"}),
            ]
        events = [json.loads(record.getMessage()) for record in logs.records]
        self.assertEqual([r.status_code for r in responses], [200, 401, 504, 403])
        self.assertEqual([e["request_id"] for e in events],
                         [r.headers["X-Request-ID"] for r in responses])
        self.assertAlmostEqual(events[0]["latency_ms"], 50)
        self.assertEqual(events[0]["profile"], "public_support")
        self.assertEqual(events[2]["provider_failure"], "timeout")
        self.assertEqual(events[3]["escalation_reason"], "always")
        self.assertEqual(events[3]["policy_block_reason"], "hosted_not_authorized")
        for sentinel in ("PRIVATE_", "fake-public", "fake-confidential"):
            self.assertNotIn(sentinel, str(events))
        snapshot = app.state.metrics.snapshot()
        self.assertEqual(set(snapshot["counts"]), set(COUNTERS))
        self.assertEqual(tuple(snapshot["counts"].values()), (4, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3))
        self.assertEqual(sum(snapshot["latency_ms"]["counts"]), 4)
        self.assertTrue(all(value is None for value in snapshot["cost_usd"].values()))

    def test_logging_failure_preserves_response(self):
        with patch("trustroute.telemetry.LOGGER.info", side_effect=RuntimeError("sink failed")):
            response = self.client.post("/v1/infer", json={"query": "question"})
        self.assertEqual(response.status_code, 200)
