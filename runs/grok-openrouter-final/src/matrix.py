"""Build the answer matrix: every item run through every tier, once.

Inputs:  data/queries.json
Outputs: output/results.json - one record per item holding both tiers' answers,
         their token counts, costs, latencies, and correctness.
"""

from __future__ import annotations

import json
import hashlib
from datetime import datetime, timezone
from src import config
from src.pricing import PRICING

from rich.console import Console
from rich.progress import BarColumn, Progress, TextColumn, TimeElapsedColumn, TimeRemainingColumn

from src.config import QUERIES_PATH, RESULTS_PATH, SELF_CONSISTENCY_K
from src.grader import grade
from src.tiers import call_llm, call_slm

console = Console()

def load_items(limit: int | None = None) -> list[dict]:
    """Load the frozen eval set, optionally truncated for a smoke run."""
    if limit is not None and limit < 3:
        raise ValueError("--limit must be at least 3 to include every difficulty bucket")
    with QUERIES_PATH.open(encoding="utf-8") as handle:
        items = json.load(handle)
    if limit is None or limit >= len(items):
        return items

    levels = ("easy", "medium", "hard")
    buckets = {lv: [i for i in items if i["difficulty"] == lv] for lv in levels}

    # Guarantee at least one item per bucket, then hand the remaining budget out
    # in proportion.
    shares = {lv: 1 for lv in levels if buckets[lv]}
    remaining = limit - sum(shares.values())
    for level in levels:
        if remaining <= 0:
            break
        extra = min(
            remaining,
            round(limit * len(buckets[level]) / len(items)),
            len(buckets[level]) - shares.get(level, 0),
        )
        shares[level] = shares.get(level, 0) + max(0, extra)
        remaining = limit - sum(shares.values())

    picked: list[dict] = []
    for level in levels:
        bucket = buckets[level]
        share = min(shares.get(level, 0), len(bucket))
        if share:
            stride = max(1, len(bucket) // share)
            picked.extend(bucket[::stride][:share])
    return picked
def build_record(item: dict, *, slm_fn=None, llm_fn=None) -> dict:
    """Run one item through both tiers plus the self-consistency samples."""
    slm_fn = slm_fn or call_slm
    llm_fn = llm_fn or call_llm
    slm = slm_fn(item["query"])
    slm_correct = grade(slm["answer"], item["gold"])

    # The first sample IS the main answer, so only k-1 additional calls.
    samples = [slm["answer"]]
    sample_cost = 0.0
    sample_latency = 0.0
    sample_calls = []
    for index in range(1, SELF_CONSISTENCY_K):
        extra = slm_fn(item["query"], sample=index)
        samples.append(extra["answer"])
        sample_cost += extra["cost_usd"]
        sample_latency += extra["latency_s"]
        sample_calls.append(extra)

    llm = llm_fn(item["query"])
    llm_correct = grade(llm["answer"], item["gold"])

    return {
        "id": item["id"],
        "query": item["query"],
        "category": item["category"],
        "difficulty": item["difficulty"],
        "gold": item["gold"],
        "numeric": item.get("numeric", False),
        "choices": item.get("choices"),
        "source": item.get("source", "authored"),
        "slm_answer": slm["answer"],
        "slm_correct": slm_correct,
        "slm_cost": slm["cost_usd"],
        "slm_latency": slm["latency_s"],
        "slm_in_tok": slm["in_tok"],
        "slm_out_tok": slm["out_tok"],
        "samples": samples,
        "sample_cost": sample_cost,
        "sample_latency": sample_latency,
        "sample_calls": sample_calls,
        "slm_server_s": slm["server_s"],
        "llm_server_s": llm["server_s"],
        "llm_server_s_available": llm.get("server_s_available", True),
        "llm_upstream_provider": llm.get("upstream_provider"),
        "slm_model": slm["model"],
        "llm_model": llm["model"],
        "llm_provider": llm.get("provider", config.LLM_PROVIDER),
        "llm_cost_source": llm.get("cost_source", "token_price_table"),
        "llm_usage": llm.get("usage"),
        "llm_generation_id": llm.get("generation_id"),
        "llm_finish_reason": llm.get("finish_reason"),
        "llm_answer": llm["answer"],
        "llm_correct": llm_correct,
        "llm_cost": llm["cost_usd"],
        "llm_latency": llm["latency_s"],
        "llm_in_tok": llm["in_tok"],
        "llm_out_tok": llm["out_tok"],
    }

def build(limit: int | None = None) -> list[dict]:
    """Build the full matrix, showing progress because this loop is slow."""
    items = load_items(limit)
    calls_per_item = SELF_CONSISTENCY_K + 1
    hosted_calls = len(items) * (calls_per_item if config.SLM_PROVIDER == "groq" else 1)
    console.print(
        f"[bold]{len(items)} items[/bold] x {calls_per_item} calls "
        f"= {len(items) * calls_per_item} model calls "
        f"({hosted_calls} hosted calls before cache hits; LLM provider: {config.LLM_PROVIDER}).\n"
        "Cached calls return instantly; a cold run on CPU can take 20-40 minutes."
    )

    records: list[dict] = []
    columns = (
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
    )
    with Progress(*columns, console=console) as progress:
        task = progress.add_task("answering", total=len(items))
        for item in items:
            records.append(build_record(item))
            progress.advance(task)

    return records

def provenance() -> dict:
    """Persist the experiment settings, never the API key."""
    return {
        "dataset_sha256": hashlib.sha256(QUERIES_PATH.read_bytes()).hexdigest(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "prompt_version": config.PROMPT_VERSION,
        "system_prompt": config.SYSTEM_PROMPT,
        "slm_provider": config.SLM_PROVIDER,
        "slm_label": config.slm_label(),
        "llm_model": config.LLM_MODEL,
        "llm_provider": config.LLM_PROVIDER,
        "slm_max_tokens": config.SLM_MAX_TOKENS,
        "llm_max_tokens": config.LLM_MAX_TOKENS,
        "temperature": config.TEMPERATURE,
        "self_consistency_k": SELF_CONSISTENCY_K,
        "self_consistency_temp": config.SELF_CONSISTENCY_TEMP,
        "headline_strictness": config.HEADLINE_STRICTNESS,
        "pricing_per_million": {model: list(rates) for model, rates in PRICING.items()},
        "synthetic": False,
    }


def save(records: list[dict], metadata: dict | None = None) -> None:
    if not records:
        raise ValueError("Cannot save an empty answer matrix")
    # Keep the guide's list-of-records format, with provenance on each row.
    metadata = metadata or provenance()
    for record in records:
        record["provenance"] = metadata
    temporary = RESULTS_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(RESULTS_PATH)
def load() -> list[dict]:
    if not RESULTS_PATH.exists():
        raise SystemExit(
            f"No answer matrix at {RESULTS_PATH}.\n"
            "Build it first:  PYTHONPATH=. uv run python -m src.main run"
        )
    with RESULTS_PATH.open(encoding="utf-8") as handle:
        records = json.load(handle)
    if not records:
        raise ValueError("The saved answer matrix is empty")
    meta = records[0].get("provenance")
    if not meta or any(r.get("provenance") != meta for r in records):
        raise ValueError("Missing or inconsistent matrix provenance; rebuild with src.main run")
    if meta["dataset_sha256"] != hashlib.sha256(QUERIES_PATH.read_bytes()).hexdigest():
        raise ValueError("Dataset changed since this run. Restore the original dataset or rebuild the matrix")
    ids = [r["id"] for r in records]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate IDs in answer matrix")
    return records

if __name__ == "__main__":
    records = build(limit=6)
    save(records)
    slm_acc = sum(r["slm_correct"] for r in records) / len(records)
    llm_acc = sum(r["llm_correct"] for r in records) / len(records)
    print(f"\nsmoke run: {len(records)} items")
    print(f"  slm accuracy : {slm_acc:.0%}")
    print(f"  llm accuracy : {llm_acc:.0%}")
    print(f"  llm cost     : ${sum(r['llm_cost'] for r in records):.6f}")
