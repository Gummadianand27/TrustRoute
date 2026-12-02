"""CPU acceptance harness. Run inside the gateway container via stdin."""
import asyncio
import hashlib
import json
import secrets
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import httpx

from trustroute import providers
from trustroute.api import create_app

CASES = [
    ("What is 17 times 6?", "102", True, None),
    ("What is 144 divided by 12?", "12", True, None),
    ("Classify 'I was charged twice' as billing or technical.", "billing", False, ["billing", "technical"]),
    ("What is the capital of Japan?", "tokyo", False, None),
    ("What element has the chemical symbol Fe?", "iron", False, None),
    ("How many minutes are in two and a half hours?", "150", True, None),
    ("Classify 'The app crashes on startup' as billing or technical.", "technical", False, ["billing", "technical"]),
    ("How many sides does a hexagon have?", "6", True, None),
    ("What is 25 percent of 84?", "21", True, None),
    ("Which is larger: 0.82 or 0.802? Reply with the number.", "0.82", True, None),
]


def host_sample():
    cpu = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    memory = {line.split(":")[0]: int(line.split()[1])
              for line in Path("/proc/meminfo").read_text().splitlines() if line.strip()}
    return sum(cpu), cpu[3] + cpu[4], (memory["MemTotal"] - memory["MemAvailable"]) / 1024


async def main():
    loaded = httpx.get(providers.OLLAMA + "/api/ps", timeout=5, trust_env=False)
    loaded.raise_for_status()
    if loaded.json()["models"]:
        raise SystemExit("Cold run requires an idle Ollama service with no resident model.")

    key = secrets.token_urlsafe(32)
    digest = hashlib.sha256(key.encode()).hexdigest()
    app = create_app(verifiers={"confidential_operations": digest})
    samples = []
    original_post = httpx.post

    def timed_post(url, **kwargs):
        started = perf_counter()
        info = {"wall_ms": None, "load_ms": None}
        try:
            response = original_post(url, **kwargs)
            if response.is_success:
                duration = response.json().get("load_duration")
                if isinstance(duration, int):
                    info["load_ms"] = duration / 1e6
            return response
        finally:
            info["wall_ms"] = (perf_counter() - started) * 1000
            samples.append(info)

    rows = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://benchmark") as client:
        if (await client.get("/health/ready")).status_code != 200:
            raise SystemExit("Ollama readiness failed.")
        with patch("trustroute.providers.httpx.post", timed_post):
            for index, (prompt, gold, numeric, choices) in enumerate(CASES):
                samples.clear()
                before = host_sample()
                start = perf_counter()
                response = await client.post("/v1/infer", headers={"X-API-Key": key}, json={
                    "query": prompt, "strictness": 4, "numeric": numeric, "choices": choices,
                })
                elapsed = (perf_counter() - start) * 1000
                after = host_sample()
                body = response.json()
                accepted = response.status_code == 200 and body.get("tier") == "slm"
                row = dict(case=index + 1, cold=index == 0, status=response.status_code,
                           accepted=accepted, correct=accepted and body["answer"].strip().casefold() == gold,
                           wall_ms=elapsed, samples=samples.copy(),
                           host_cpu_pct=100 * (1 - (after[1] - before[1]) / max(1, after[0] - before[0])),
                           host_used_mib=after[2])
                rows.append(row)
                print(json.dumps(row), flush=True)

    warm = sorted(r["wall_ms"] for r in rows[1:])
    wall_s = sum(r["wall_ms"] for r in rows) / 1000
    rpm = len(rows) * 60 / wall_s
    accepted = sum(r["accepted"] for r in rows)
    stats = app.state.metrics.snapshot()["counts"]
    print(json.dumps(dict(
        warm_p50_ms=median(warm), warm_p95_ms=warm[-1],
        all_requests_p95_ms=max(r["wall_ms"] for r in rows),
        passes_provisional_target=accepted == len(rows) and max(r["wall_ms"] for r in rows) <= 30000,
        requests_per_minute=rpm, failure_rate=(len(rows) - accepted) / len(rows),
        deadline_or_timeout_rate=sum(r["status"] == 504 for r in rows) / len(rows),
        provider_attempt_timeouts=stats["provider_timeouts"],
        labeled_correct=sum(r["correct"] for r in rows), verifier_accepted=accepted,
        compute_usd_per_1000_requests=0.192 * 1000 / (60 * rpm),
    )))


if __name__ == "__main__":
    asyncio.run(main())
