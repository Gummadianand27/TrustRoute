import asyncio
import hashlib
import threading
import unittest

import httpx

from trustroute.api import create_app
from trustroute.resilience import ResilientProvider, Settings
from trustroute.workload import WorkloadSettings


class WorkloadTests(unittest.IsolatedAsyncioTestCase):
    async def wait_for_queue(self, app):
        async with asyncio.timeout(2):
            while app.state.metrics.snapshot()["waiting_requests"] != 1:
                await asyncio.sleep(0)

    def gateway(self, provider, **settings):
        verifiers = {name: hashlib.sha256(key.encode()).hexdigest() for name, key in
                     [("public_support", "fake-public"), ("confidential_operations", "fake-private")]}
        return create_app(provider, verifiers=verifiers, workload_settings=WorkloadSettings(**settings),
                          resilience=ResilientProvider(Settings(deadline=settings.get("queue_seconds", 5) / 2),
                                                       wait=lambda _: None))

    @staticmethod
    async def infer(client, key="fake-public", strictness=4):
        return await client.post("/v1/infer", headers={"X-API-Key": key},
                                 json={"query": "PRIVATE_PROMPT", "strictness": strictness})

    async def test_saturation_cancellation_and_permit_release(self):
        entered = asyncio.Event()
        release = threading.Event()
        self.addCleanup(release.set)
        calls = []
        loop = asyncio.get_running_loop()

        def provider(query, sample=0, *, timeout):
            calls.append(sample)
            if len(calls) == 1:
                loop.call_soon_threadsafe(entered.set)
                if not release.wait(3):
                    raise RuntimeError("test gate timed out")
                raise TimeoutError("private transient")
            if len(calls) == 5:
                raise ValueError("private failure")
            return dict(answer="Answer: 42", model="qwen", tier="slm", cost_usd=0,
                        latency_s=0, server_s=0)

        app = self.gateway(provider, concurrent=1, waiting=1)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://localhost") as client:
            first = asyncio.create_task(self.infer(client))
            await asyncio.wait_for(entered.wait(), 2)
            queued = asyncio.create_task(self.infer(client))
            await self.wait_for_queue(app)
            rejected = await self.infer(client)
            self.assertEqual(rejected.status_code, 503)
            self.assertEqual(rejected.json()["error"], "queue_saturated")
            self.assertNotIn("PRIVATE_PROMPT", rejected.text)
            self.assertEqual(calls, [0])
            self.assertEqual(app.state.metrics.snapshot()["active_inference"], 1)
            queued.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await queued
            self.assertEqual(app.state.metrics.snapshot()["waiting_requests"], 0)
            release.set()
            self.assertEqual((await first).status_code, 200)
            self.assertEqual(calls, [0, 0, 1, 2])
            self.assertEqual((await self.infer(client, strictness=0)).status_code, 502)
            self.assertEqual((await self.infer(client, strictness=0)).status_code, 200)
            self.assertEqual(app.state.metrics.snapshot()["active_inference"], 0)

    async def test_queue_deadline(self):
        def provider(query, sample=0, *, timeout):
            release.wait(2)
            return {}

        release = threading.Event()
        self.addCleanup(release.set)
        app = self.gateway(provider, concurrent=1, waiting=1, queue_seconds=0.2)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://localhost") as client:
            first = asyncio.create_task(self.infer(client))
            async with asyncio.timeout(1):
                while not app.state.metrics.snapshot()["active_inference"]:
                    await asyncio.sleep(0)
            queued = await self.infer(client)
            release.set()
            await first
        self.assertEqual(queued.status_code, 504)
        self.assertEqual(queued.json()["error"], "admission_deadline")
        self.assertEqual(app.state.metrics.snapshot()["counts"]["admission_deadlines"], 1)

    async def test_concurrent_rate_limit_is_per_profile(self):
        def provider(query, sample=0, *, timeout):
            return dict(answer="Answer: 42", model="qwen", tier="slm", cost_usd=0,
                        latency_s=0, server_s=0)

        app = self.gateway(provider, burst=1)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://localhost") as client:
            responses = await asyncio.gather(
                self.infer(client), self.infer(client), self.infer(client, "fake-private")
            )
        self.assertEqual(sorted(r.status_code for r in responses), [200, 200, 429])
        denied = next(r for r in responses if r.status_code == 429)
        self.assertEqual(denied.json(), {"error": "rate_limited",
                                         "request_id": denied.headers["X-Request-ID"]})

    async def test_cancelled_active_worker_keeps_permit_and_starts_no_more_work(self):
        from trustroute.hosted import HostedSettings
        from unittest.mock import patch

        for transient in (False, True):
            with self.subTest(transient=transient):
                entered = asyncio.Event()
                release = threading.Event()
                self.addCleanup(release.set)
                loop = asyncio.get_running_loop()
                calls = []

                def provider(query, sample=0, *, timeout):
                    calls.append(sample)
                    loop.call_soon_threadsafe(entered.set)
                    if not release.wait(3):
                        raise RuntimeError("test gate timed out")
                    if transient:
                        raise TimeoutError("PRIVATE_UPSTREAM")
                    return dict(answer="Answer: PRIVATE_REJECTED", model="qwen", tier="slm",
                                cost_usd=0, latency_s=0, server_s=0)

                verifier = hashlib.sha256(b"fake-public").hexdigest()
                app = create_app(
                    provider, verifiers={"public_support": verifier},
                    workload_settings=WorkloadSettings(concurrent=1, waiting=0),
                    hosted_settings=HostedSettings("approved/test", "Approved", "0.01"),
                    budgets={"public_support": "0.01"},
                    hosted_transport=lambda *_: self.fail("Hosted work started after cancellation"),
                )
                with patch("trustroute.api.Budget.reserve") as reserve, self.assertLogs(
                    "trustroute.inference", "INFO"
                ) as logs:
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                                 base_url="http://localhost") as client:
                        task = asyncio.create_task(self.infer(client, strictness=5))
                        await asyncio.wait_for(entered.wait(), 2)
                        task.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await task
                        rejected = await self.infer(client)
                        self.assertEqual(rejected.status_code, 503)
                        self.assertEqual(app.state.metrics.snapshot()["active_inference"], 1)
                        release.set()
                        async with asyncio.timeout(2):
                            while app.state.metrics.snapshot()["active_inference"]:
                                await asyncio.sleep(0)
                    reserve.assert_not_called()
                self.assertEqual(calls, [0])
                for sentinel in ("PRIVATE_", "fake-public"):
                    self.assertNotIn(sentinel, str(logs.output))
