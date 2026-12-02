import argparse
import asyncio
import hashlib
import json
import logging
import os
import platform
import re
import secrets
import sys
from pathlib import Path
from time import perf_counter

import httpx

from trustroute import providers
from trustroute.adapter import build_router
from trustroute.api import create_app

DATA = Path(__file__).with_name("prompts-v1.json")
PIN = "2a654d98e6fba55d452b7043684e9b57a947e393bbffa62485a7aac05ee4eefd"
VERIFY = build_router(None, None).__globals__["should_escalate"]
GRADER = VERIFY.__globals__["extract_answer"].__globals__
UNITS = {
    "numeric-1": "minutes?|min", "numeric-2": "grams?|g", "numeric-3": "minutes?|min",
    "numeric-4": "met(?:er|re)s?|m", "numeric-5": "lit(?:er|re)s?|l",
    "numeric-6": "feet|foot|ft", "numeric-7": "centimet(?:er|re)s?|cm",
    "numeric-8": "pounds?|lbs?", "multistep-1": "pens?", "multistep-3": "dollars?|usd",
    "multistep-4": "lit(?:er|re)s?|l", "multistep-5": "grams?|g",
    "multistep-7": "met(?:er|re)s?|m", "multistep-8": "km/h|kph",
    "multistep-9": "%|percent", "multistep-10": "dollars?|usd",
    "multistep-11": "batteries", "multistep-12": "seconds?|sec|s",
}


def score(item, normalized):
    if not normalized:
        return "incorrect"
    label = item["label"]
    if item["category"] == "ambiguous":
        abstains = re.match(
            r"(?:cannot|can't|can not|impossible to|unable to) (?:be )?(?:determined?|calculated?|known|know|inferred?|answered?)\b",
            normalized,
        )
        if abstains or normalized in {"insufficient information", "not enough information",
                                      "undetermined", "unknown", "not specified", "cannot be determined from the given information"}:
            return "correct"
        if re.fullmatch(r"(?:[$]?\d[\w .:$%/-]*|yes|no)", normalized):
            return "incorrect"
        return "review"
    if item["numeric"]:
        unit = UNITS.get(item["id"], "")
        suffix = rf"(?:\s*(?:{unit}))?" if unit else ""
        currency = r"\$?" if item["id"] in {"multistep-3", "multistep-10"} else ""
        match = re.fullmatch(currency + r"(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|-?\.\d+)" + suffix, normalized)
        if match:
            return "correct" if float(match[1].replace(",", "")) == label else "incorrect"
        return "review"
    if normalized in {GRADER["normalize"](x) for x in [label, *item["aliases"]]}:
        return "correct"
    if item["choices"] and normalized in item["choices"]:
        return "incorrect"
    return "review"


class Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.event = None

    def emit(self, record):
        self.event = json.loads(record.getMessage())


async def run(args):
    providers.OLLAMA = "http://127.0.0.1:11434"
    models = httpx.get(providers.OLLAMA + "/api/tags", timeout=5, trust_env=False).json()["models"]
    if not any(m["name"] == providers.QWEN and m["digest"] == PIN for m in models):
        raise SystemExit("Approved model digest unavailable")
    version = httpx.get(providers.OLLAMA + "/api/version", timeout=5, trust_env=False).json()["version"]
    dataset = DATA.read_bytes()
    prompts = json.loads(dataset)["prompts"]
    logger = logging.getLogger("trustroute.inference")
    capture = Capture()
    logger.handlers = [capture]
    logger.propagate = False
    logger.setLevel(logging.INFO)
    attempts = []

    def local(query, sample=0, *, timeout):
        start = perf_counter()
        row = {"sample": sample}
        try:
            result = providers.call_slm(query, sample, timeout=timeout)
            row["raw"] = result["answer"]
            return result
        except Exception as exc:
            row["error_type"] = type(exc).__name__
            raise
        finally:
            row["ms"] = (perf_counter() - start) * 1000
            attempts.append(row)

    key = secrets.token_urlsafe()
    app = create_app(call_slm=local, verifiers={"confidential_operations": hashlib.sha256(key.encode()).hexdigest()})
    start = perf_counter()
    with args.output.open("x", encoding="utf-8") as stream:
        def emit(row):
            print(json.dumps(row), file=stream, flush=True)

        emit(dict(kind="config", dataset_sha256=hashlib.sha256(dataset).hexdigest(),
                  digest=PIN, model=providers.QWEN, ollama=version, trials=args.trials,
                  strictness=4, samples=3, profile="confidential_operations", hosted_enabled=False,
                  temperatures=[0, .7, .7], num_predict=160, think=False, concurrency=1,
                  order="dataset order, repeated in rounds", provider_timeout_s=20,
                  deadline_s=60, host=platform.platform(), logical_cpu=os.cpu_count(),
                  python=sys.version.split()[0], httpx=httpx.__version__,
                  system_prompt_sha256=hashlib.sha256(providers.SYSTEM.encode()).hexdigest(),
                  ollama_initially_loaded=[m["name"] for m in httpx.get(
                      providers.OLLAMA + "/api/ps", timeout=5, trust_env=False).json()["models"]]))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
            for trial in range(1, args.trials + 1):
                for item in prompts:
                    attempts.clear()
                    capture.event = None
                    before = perf_counter()
                    response = await client.post("/v1/infer", headers={"X-API-Key": key},
                                                 json={k: item[k] for k in ("query", "numeric", "choices")} | {"strictness": 4})
                    elapsed = (perf_counter() - before) * 1000
                    event = capture.event or {}
                    normalized = {}
                    for row in attempts:
                        if "raw" in row:
                            answer = GRADER["extract_answer"](row.pop("raw"))
                            value = GRADER["normalize"](answer)
                            normalized[row["sample"]] = value
                            row["correctness"] = score(item, value)
                            if row["correctness"] == "review":
                                row["review_answer"] = answer
                    emit(dict(kind="trial", id=item["id"], category=item["category"], trial=trial,
                              status=response.status_code, ms=elapsed,
                              normalized_distinct=len(set(normalized.values()) - {""}),
                              attempts=list(attempts), **{field: event.get(field) for field in (
                                  "escalated", "escalation_reason", "policy_block_reason",
                                  "provider_failure", "timeout_count", "retry_count")}))
                print(f"Completed round {trial}/{args.trials}", flush=True)
        emit(dict(kind="complete", wall_s=perf_counter() - start))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--trials", type=int, default=3)
    asyncio.run(run(parser.parse_args()))
