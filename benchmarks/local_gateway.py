"""Run from repository root with python -m benchmarks.local_gateway."""
import asyncio
import hashlib
from statistics import median
from time import perf_counter, sleep

import httpx

from trustroute.api import create_app
from trustroute.policy import POLICIES, authenticate
from trustroute.providers import result
from trustroute.workload import WorkloadSettings

KEY = "synthetic-benchmark-key"
VERIFIERS = {"public_support": hashlib.sha256(KEY.encode()).hexdigest()}


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[int((len(ordered) - 1) * fraction)]


async def measure(label, delay, batch, rounds):
    def fake(query, sample=0, *, timeout):
        if delay:
            sleep(delay)
        return result("Answer: 42", "fake-qwen", "slm")

    app = create_app(fake, verifiers=VERIFIERS,
                     workload_settings=WorkloadSettings(burst=1000))
    waits = []
    latencies = []

    def capture(event):
        waits.append(event["queue_wait_ms"])

    # Capture only the numeric queue measurement from each request event.
    from unittest.mock import patch
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://localhost") as client:
        async def request():
            start = perf_counter()
            response = await client.post("/v1/infer", json={"query": "synthetic"},
                                         headers={"X-API-Key": KEY})
            response.raise_for_status()
            latencies.append((perf_counter() - start) * 1000)

        await request()
        latencies.clear()
        with patch("trustroute.api.emit", capture):
            start = perf_counter()
            for _ in range(rounds):
                await asyncio.gather(*(request() for _ in range(batch)))
            elapsed = perf_counter() - start
    print(f"{label}: n={len(latencies)}, p50={median(latencies):.3f}ms, "
          f"p95={percentile(latencies, .95):.3f}ms, "
          f"queue p50={median(waits):.3f}ms, queue p95={percentile(waits, .95):.3f}ms, "
          f"throughput={len(latencies) / elapsed:.1f} requests/s")


async def main():
    start = perf_counter()
    for _ in range(20000):
        policy = authenticate(KEY, VERIFIERS)
        assert policy is POLICIES["public_support"] and policy.local and policy.hosted
    print(f"Authentication and policy lookup: {(perf_counter() - start) * 50:.3f} us/call")
    await measure("No model delay, serial", 0, 1, 300)
    await measure("10ms/sample, batches of six, two workers", .01, 6, 25)


if __name__ == "__main__":
    asyncio.run(main())
