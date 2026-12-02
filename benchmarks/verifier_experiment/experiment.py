import asyncio
import hashlib
import json
import logging
import platform
import secrets
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from time import perf_counter_ns
import re

import httpx

from trustroute import providers
from trustroute.adapter import build_router
from trustroute.api import create_app

ROOT = Path(__file__).parent
DATA = ROOT / "heldout-v1.json"
PIN = "2a654d98e6fba55d452b7043684e9b57a947e393bbffa62485a7aac05ee4eefd"
BASE = build_router(None, None).__globals__["should_escalate"]
V = BASE.__globals__
EXTRACT = V["extract_answer"]
ABSTENTION = re.compile(r"(?:insufficient (?:information|data)|not enough information|(?:cannot|can't|can not) (?:be )?(?:determined?|calculated?)|unknown|undetermined|not specified)(?:[.!])?", re.I)


def canonical(task, raw):
    value = V["normalize"](EXTRACT(raw))
    if task["numeric"]:
        units = "|".join(re.escape(u.lower()) for u in task["units"])
        suffix = rf"(?:\s*(?:{units}))?" if units else ""
        number = re.fullmatch(r"(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|-?\.\d+)" + suffix, value)
        return Decimal(number[1].replace(",", "")) if number else None
    if task["choices"]:
        return value if value in task["choices"] else None
    if re.fullmatch(r"[\w][\w .'-]*", value):
        return re.sub(r"^the ", "", value)
    return None


def candidate(task, samples, abstention=False):
    # Exact abstentions can be delivered only when every sample agrees to abstain.
    # No answer key or missing-information rubric is available to the verifier.
    if abstention and all(ABSTENTION.fullmatch(EXTRACT(raw).strip()) for raw in samples):
        return False, "unanimous_abstention"
    if any(V["is_hedging"](raw) or ABSTENTION.fullmatch(EXTRACT(raw).strip()) for raw in samples):
        return True, "uncertainty"
    values = [canonical(task, raw) for raw in samples]
    if None in values:
        return True, "unrecognized_form"
    if len(set(values)) != 1:
        return True, "disagree"
    return False, "canonical_agreement"


def grade(item, raw):
    answer = EXTRACT(raw).strip()
    if ABSTENTION.fullmatch(answer):
        return "correct" if item["missing"] else "incorrect"
    if item["missing"]:
        if re.fullmatch(r"[\d:$.,% -]+", answer):
            return "incorrect"
        return "review"
    if item["numeric"]:
        # Full extracted answer must be a scalar. Explanations need review.
        val = canonical(item, raw)
        return "review" if val is None else "correct" if val == Decimal(item["label"]) else "incorrect"
    norm = V["normalize"](answer)
    if re.sub(r"^the ", "", norm) in {V["normalize"](x) for x in [item["label"], *item["aliases"]]}:
        return "correct"
    return "incorrect" if item["choices"] and norm in item["choices"] else "review"


async def capture():
    providers.OLLAMA = "http://127.0.0.1:11434"
    models = httpx.get(providers.OLLAMA + "/api/tags", timeout=5, trust_env=False).json()["models"]
    assert any(m["name"] == providers.QWEN and m["digest"] == PIN for m in models)
    outputs = []
    def local(query, sample=0, *, timeout):
        result = providers.call_slm(query, sample, timeout=timeout)
        outputs.append((sample, result["answer"]))
        return result
    key = secrets.token_urlsafe()
    app = create_app(call_slm=local, verifiers={"confidential_operations": hashlib.sha256(key.encode()).hexdigest()})
    with (ROOT / "captures-v1.jsonl").open("x", encoding="utf-8") as stream:
        def write(record):
            print(json.dumps(record), file=stream, flush=True)
        write(dict(digest=PIN, dataset=hashlib.sha256(DATA.read_bytes()).hexdigest(),
                   implementation=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                   host=platform.platform(), ollama=httpx.get(providers.OLLAMA + "/api/version", trust_env=False).json()["version"],
                   strictness=4, concurrency=1, repeats=1, temperatures=[0,.7,.7], num_predict=160,
                   provider_timeout_s=20, request_deadline_s=60, think=False, profile="confidential_operations",
                   hosted=False, system_prompt_sha256=hashlib.sha256(providers.SYSTEM.encode()).hexdigest()))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
            for index, item in enumerate(json.loads(DATA.read_bytes())["prompts"], 1):
                outputs.clear()
                start = perf_counter_ns()
                response = await client.post("/v1/infer", headers={"X-API-Key":key},
                                             json={k:item[k] for k in ("query","numeric","choices")} | {"strictness":4})
                write(dict(id=item["id"], status=response.status_code, outputs=outputs,
                           ms=(perf_counter_ns()-start)/1e6))
                if index % 20 == 0:
                    print(f"Captured {index}/100", flush=True)


if __name__ == "__main__":
    asyncio.run(capture())
