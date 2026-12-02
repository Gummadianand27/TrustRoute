"""Score every strategy and assemble the leaderboard.

Inputs:  output/results.json (the answer matrix)
Outputs: a dict of computed rows, plus the dataset provenance stamp
"""

from __future__ import annotations

import hashlib
import subprocess

from src.config import HEADLINE_STRICTNESS, QUERIES_PATH, STRICTNESS_LEVELS
from src.stats import mcnemar_exact, paired_bootstrap_ratio, paired_bootstrap_diff, bootstrap_ci
from src.strategies import (
    Result, all_slm, baseline, cascade, oracle_router, random_router,
    verifier_confusion,
)

def dataset_stamp() -> str:
    """Identify exactly which eval set produced these numbers."""
    digest = hashlib.sha256(QUERIES_PATH.read_bytes()).hexdigest()[:12]
    try:
        commit = subprocess.run(
            ["git", "log", "-1", "--format=%h", "--", str(QUERIES_PATH)],
            capture_output=True, text=True, timeout=10, cwd=QUERIES_PATH.parent,
        ).stdout.strip()
    except Exception:  # noqa: BLE001 - provenance is best-effort
        commit = ""
    return f"sha256:{digest}" + (f" git:{commit}" if commit else " git:UNCOMMITTED")

def build_rows(records: list[dict]) -> dict:
    """Compute every strategy, control, and derived statistic."""
    if not records:
        raise ValueError("Cannot evaluate an empty matrix")
    meta = records[0].get("provenance", {})
    headline_level = meta.get("headline_strictness", HEADLINE_STRICTNESS)
    base = baseline(records)
    floor = all_slm(records)

    cascades = [cascade(records, level) for level in STRICTNESS_LEVELS]
    headline = cascade(records, headline_level)
    # Controls are drawn at the headline cascade's own routing rate, so the
    # comparison is at matched call rate, NOT necessarily matched token cost.
    rate = headline.llm_rate
    rnd = random_router(records, rate)
    orc = oracle_router(records, rate)

    def summarise(result: Result) -> dict:
        savings = 1 - (result.cost_usd / base.cost_usd) if base.cost_usd else 0.0

        # A synthetic row carries an expected accuracy, not a realised per-item
        # vector, so a CI or a paired p-value computed from it would describe
        # arithmetic rather than evidence.
        if result.synthetic:
            return {
                "name": result.name, "accuracy": result.accuracy, "ci": None,
                "cost_usd": result.cost_usd, "savings": savings,
                "llm_rate": result.llm_rate,
                "retention": result.accuracy / base.accuracy if base.accuracy else 0.0,
                "retention_ci": None, "mcnemar_p": None, "discordant": None,
                "p50": result.p50_latency, "max": result.max_latency,
                "detail": result.detail, "synthetic": True,
            }

        lo, hi = bootstrap_ci(result.outcomes)
        ratio, r_lo, r_hi = paired_bootstrap_ratio(result.outcomes, base.outcomes)
        b, c, p = mcnemar_exact(result.outcomes, base.outcomes)
        diff, d_lo, d_hi = paired_bootstrap_diff(result.outcomes, base.outcomes)
        return {
            "name": result.name, "accuracy": result.accuracy, "ci": (lo, hi),
            "cost_usd": result.cost_usd, "savings": savings,
            "llm_rate": result.llm_rate, "retention": ratio,
            "retention_ci": (r_lo, r_hi), "mcnemar_p": p, "discordant": (b, c),
            "p50": result.p50_latency, "max": result.max_latency,
            "detail": result.detail, "synthetic": False,
            "paired_diff": diff, "paired_diff_ci": (d_lo, d_hi),
        }

    return {
        "n": len(records),
        "stamp": dataset_stamp(),
        "provenance": meta,
        "synthetic_run": meta.get("synthetic", False),
        "baseline": summarise(base),
        "all_slm": summarise(floor),
        "cascades": [summarise(c) for c in cascades],
        "headline": summarise(headline),
        "headline_strictness": headline_level,
        "random": summarise(rnd),
        "oracle": summarise(orc),
        "confusions": {
            level: verifier_confusion(records, level) for level in STRICTNESS_LEVELS
        },
        "curve": [
            {"strictness": level, "llm_rate": c.llm_rate,
             "accuracy": c.accuracy, "cost_usd": c.cost_usd}
            for level, c in zip(STRICTNESS_LEVELS, cascades)
        ],
        "chord": {"slm": (0.0, floor.accuracy), "llm": (1.0, base.accuracy)},
        "oracle_curve": [
            {"llm_rate": r, "accuracy": oracle_router(records, r).accuracy}
            for r in [i / 20 for i in range(21)]
        ],
        "random_curve": [
            {"llm_rate": r,
             "accuracy": floor.accuracy + r * (base.accuracy - floor.accuracy)}
            for r in [i / 20 for i in range(21)]
        ],
        "by_category": category_breakdown(records),
        "mix": mix_sensitivity(records, headline_level),
    }

def mix_sensitivity(records: list[dict], headline_level: int = HEADLINE_STRICTNESS) -> list[dict]:
    """How much the headline depends on the traffic mix, not on the router."""
    slices = [
        ("easy only", lambda r: r["difficulty"] == "easy"),
        ("easy + medium", lambda r: r["difficulty"] in ("easy", "medium")),
        ("full evaluated mix", lambda _r: True),
        ("hard only", lambda r: r["difficulty"] == "hard"),
    ]

    out: list[dict] = []
    for label, keep in slices:
        subset = [r for r in records if keep(r)]
        if not subset:
            continue
        base_cost = sum(r["llm_cost"] for r in subset)
        slm_acc = sum(r["slm_correct"] for r in subset) / len(subset)
        wrong = [r for r in subset if not r["slm_correct"]]
        must_escalate = len(wrong) / len(subset)
        # Guide's all-SLM-error coverage reference, extended for a paid SLM.
        # This is not a universal optimum when the LLM also makes errors.
        coverage_cost = sum(r["llm_cost"] if not r["slm_correct"] else r["slm_cost"] for r in subset)
        ceiling = 1 - coverage_cost / base_cost if base_cost else 0.0

        casc = cascade(subset, headline_level)
        out.append({
            "slice": label, "n": len(subset),
            "slm_accuracy": slm_acc, "must_escalate": must_escalate,
            "max_savings": ceiling,
            "cascade_savings": 1 - (casc.cost_usd / base_cost) if base_cost else 0.0,
            "cascade_accuracy": casc.accuracy,
        })
    return out
def category_breakdown(records: list[dict]) -> dict[str, dict[str, float]]:
    """Per-category accuracy for both tiers."""
    out: dict[str, dict[str, float]] = {}
    for record in records:
        bucket = out.setdefault(record["difficulty"], {"n": 0, "slm": 0, "llm": 0})
        bucket["n"] += 1
        bucket["slm"] += record["slm_correct"]
        bucket["llm"] += record["llm_correct"]

    return {
        key: {"n": v["n"], "slm": v["slm"] / v["n"], "llm": v["llm"] / v["n"]}
        for key, v in out.items()
    }

if __name__ == "__main__":
    from src.matrix import load

    rows = build_rows(load())
    print(f"n = {rows['n']}   dataset {rows['stamp']}")
    for key in ("baseline", "all_slm", "headline", "random", "oracle"):
        row = rows[key]
        print(
            f"{row['name']:34s} acc={row['accuracy']:6.1%} "
            f"cost=${row['cost_usd']:.6f} savings={row['savings']:6.1%} "
            f"llm={row['llm_rate']:5.1%}"
        )
