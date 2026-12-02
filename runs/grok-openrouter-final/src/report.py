"""Render the leaderboard to the terminal and to output/leaderboard.md.

Inputs:  the dict from src/evaluate.build_rows
Outputs: a Rich table on stdout and a committed markdown artifact
"""

from __future__ import annotations

from rich.console import Console
from rich.table import Table

from src.config import LEADERBOARD_PATH, LLM_MODEL, slm_label

console = Console()

# Declared before any run. Quoting a different operating point after seeing the
# results would be choosing the threshold to fit the headline.
CRITERION = (
    "Supported iff the lower bound of the 95% CI on quality retention is "
    ">= 0.90 while the LLM-call rate is <= 0.20."
)
def _rows_for_table(data: dict) -> list[dict]:
    return [data["baseline"], data["all_slm"], data["random"], data["oracle"], data["headline"]]

def render_terminal(data: dict) -> None:
    if data.get("synthetic_run"):
        console.print("[bold yellow]SYNTHETIC DEMO - fabricated test responses; not model measurements[/bold yellow]")
    table = Table(
        title=f"SLM+LLM router  ·  n={data['n']}  ·  {data['stamp']}",
        pad_edge=False,
    )
    table.add_column("strategy", style="bold", no_wrap=True)
    table.add_column("acc", justify="right")
    table.add_column("95% CI", justify="right", no_wrap=True)
    table.add_column("cost $", justify="right")
    table.add_column("save", justify="right")
    table.add_column("LLM", justify="right")
    table.add_column("reten", justify="right")
    table.add_column("p50s", justify="right")

    for row in _rows_for_table(data):
        ci = "-" if row["ci"] is None else f"{row['ci'][0]:.0%}-{row['ci'][1]:.0%}"
        table.add_row(
            row["name"], f"{row['accuracy']:.1%}", ci,
            f"{row['cost_usd']:.5f}", f"{row['savings']:.0%}",
            f"{row['llm_rate']:.0%}", f"{row['retention']:.3f}",
            f"{row['p50']:.1f}" if row["p50"] else "-",
        )
    console.print(table)
    sweep = Table(title="deferral sweep · verifier strictness")
    sweep.add_column("strictness", justify="right")
    sweep.add_column("LLM rate", justify="right")
    sweep.add_column("accuracy", justify="right")
    sweep.add_column("cost", justify="right")
    sweep.add_column("verifier precision", justify="right")
    sweep.add_column("verifier recall", justify="right")
    for point in data["curve"]:
        conf = data["confusions"][point["strictness"]]
        sweep.add_row(
            str(point["strictness"]), f"{point['llm_rate']:.0%}",
            f"{point['accuracy']:.1%}", f"${point['cost_usd']:.5f}",
            f"{conf['precision']:.0%}", f"{conf['recall']:.0%}",
        )
    console.print(sweep)

    mix = Table(title="error-coverage cost reference · by traffic slice")
    mix.add_column("traffic slice")
    mix.add_column("n", justify="right")
    mix.add_column("SLM acc", justify="right")
    mix.add_column("SLM error rate", justify="right")
    mix.add_column("error-cover savings", justify="right")
    mix.add_column("cascade saves", justify="right")
    for row in data["mix"]:
        mix.add_row(
            row["slice"], str(row["n"]), f"{row['slm_accuracy']:.0%}",
            f"{row['must_escalate']:.0%}", f"{row['max_savings']:.0%}",
            f"{row['cascade_savings']:.0%}",
        )
    console.print(mix)

    buckets = Table(title="accuracy by difficulty")
    buckets.add_column("bucket")
    buckets.add_column("n", justify="right")
    buckets.add_column("SLM", justify="right")
    buckets.add_column("LLM", justify="right")
    buckets.add_column("gap", justify="right")
    for level in ("easy", "medium", "hard"):
        stats = data["by_category"].get(level)
        if stats:
            buckets.add_row(
                level, str(stats["n"]), f"{stats['slm']:.0%}",
                f"{stats['llm']:.0%}", f"{stats['llm'] - stats['slm']:+.0%}",
            )
    console.print(buckets)
    passed, detail = verdict(data)
    label = "DEMO ONLY" if data.get("synthetic_run") else ("MET" if passed else "NOT MET")
    console.print(f"{label}: {detail}", markup=False)

def verdict(data: dict) -> tuple[bool, str]:
    """Apply the pre-registered criterion to the headline operating point."""
    row = data["headline"]
    retention_lo = row["retention_ci"][0]
    passed = retention_lo >= 0.90 and row["llm_rate"] <= 0.20
    detail = (
        f"retention {row['retention']:.3f} "
        f"(95% CI {row['retention_ci'][0]:.3f}-{row['retention_ci'][1]:.3f}), "
        f"LLM-call rate {row['llm_rate']:.0%}"
    )
    return passed, detail
def render_markdown(data: dict, path=None) -> None:
    passed, detail = verdict(data)
    lines: list[str] = [
        "# SLM+LLM router leaderboard",
        "",
        f"- items: **{data['n']}**",
        f"- dataset: `{data['stamp']}`",
        f"- small tier: `{data.get('provenance', {}).get('slm_label', slm_label())}`",
        f"- large tier: `{data.get('provenance', {}).get('llm_model', LLM_MODEL)}`",
        f"- large-tier provider: `{data.get('provenance', {}).get('llm_provider', 'groq')}`",
        f"- headline operating point: verifier strictness "
        f"**{data['headline_strictness']}**",
        "",
        "## Pre-registered criterion",
        "",
        f"> {CRITERION}",
        "",
        f"**{'DEMO ONLY' if data.get('synthetic_run') else ('MET' if passed else 'NOT MET')}** - {detail}",
        "",
        "## Strategies",
        "",
        "| strategy | accuracy | 95% CI | cost (USD) | savings | LLM rate | retention | McNemar p |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    if data.get("synthetic_run"):
        lines[2:2] = ["> SYNTHETIC DEMO: fabricated responses, costs and timings. Not evidence of model accuracy or savings.", ""]
    for row in _rows_for_table(data):
        ci = "-" if row["ci"] is None else f"{row['ci'][0]:.0%}–{row['ci'][1]:.0%}"
        p = "-" if row["mcnemar_p"] is None else f"{row['mcnemar_p']:.3f}"
        lines.append(
            f"| {row['name']} | {row['accuracy']:.1%} | {ci} | "
            f"${row['cost_usd']:.5f} | {row['savings']:.1%} | {row['llm_rate']:.0%} | "
            f"{row['retention']:.3f} | {p} |"
        )
    lines.append("")
    lines.append(
        "The random row is an expectation over "
        "1,000 draws, not a realised per-item vector, so a confidence interval "
        "and a paired p-value are not defined for it."
    )

    lines += [
        "",
        "## Deferral sweep",
        "",
        "| strictness | LLM rate | accuracy | cost (USD) | verifier precision | verifier recall |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for point in data["curve"]:
        conf = data["confusions"][point["strictness"]]
        lines.append(
            f"| {point['strictness']} | {point['llm_rate']:.0%} | "
            f"{point['accuracy']:.1%} | ${point['cost_usd']:.5f} | "
            f"{conf['precision']:.0%} | {conf['recall']:.0%} |"
        )

    lines += [
        "",
        "## Error-coverage cost reference",
        "",
        "The guide's error-coverage reference sends every SLM error to the LLM "
        "and uses the SLM elsewhere. It includes paid-SLM cost on retained items. "
        "This is an answer-key reference, not a universal savings ceiling: the LLM "
        "can also be wrong, and equal aggregate accuracy need not require fixing every SLM error.",
        "",
        "Compare cascade savings alongside accuracy; exceeding this cost reference "
        "alone does not show that routing is better.",
        "",
        "| traffic slice | n | SLM accuracy | SLM error rate | error-cover savings | cascade savings | cascade accuracy |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in data["mix"]:
        lines.append(
            f"| {row['slice']} | {row['n']} | {row['slm_accuracy']:.0%} | "
            f"{row['must_escalate']:.0%} | {row['max_savings']:.0%} | "
            f"{row['cascade_savings']:.0%} | {row['cascade_accuracy']:.0%} |"
        )

    lines += [
        "",
        "## Accuracy by difficulty",
        "",
        "| bucket | n | SLM | LLM | gap |",
        "|---|---:|---:|---:|---:|",
    ]
    for level in ("easy", "medium", "hard"):
        stats = data["by_category"].get(level)
        if stats:
            lines.append(
                f"| {level} | {stats['n']} | {stats['slm']:.0%} | "
                f"{stats['llm']:.0%} | {stats['llm'] - stats['slm']:+.0%} |"
            )

    lines += [
        "",
        "## Reading this table",
        "",
        "Controls match the headline LLM-call budget, not necessarily dollar cost. "
        "For a free SLM, savings = 1 - (selected LLM token cost / all-LLM token cost). "
        "This equals 1 - call rate only when per-query LLM costs are equal. The "
        "random and oracle policies choose a tier up front; the cascade also pays "
        "for its SLM work and any self-consistency samples on escalated items. "
        "The oracle uses at most the call budget and may make fewer calls.",
        "",
        "The local tier's $0 is marginal API cost; hardware and electricity are excluded. "
        "OpenRouter calls use the API-reported usage.cost, including billed reasoning "
        "and any provider cache discount; Groq calls use the configured token-price table. "
        "Cached calls retain original token costs and timing. Inference latency "
        "includes SDK queueing/retries but excludes deliberate inter-request pacing.",
        "",
    ]

    lines += ["## Latency and paired accuracy differences", "",
              "| strategy | p50 seconds | max seconds | accuracy delta vs LLM | paired 95% CI |",
              "|---|---:|---:|---:|---:|"]
    for row in _rows_for_table(data):
        if row["synthetic"]:
            continue
        lo, hi = row["paired_diff_ci"]
        latency = f"{row['p50']:.2f} | {row['max']:.2f}" if row["p50"] else "- | -"
        lines.append(f"| {row['name']} | {latency} | {row['paired_diff']:+.1%} | {lo:+.1%} to {hi:+.1%} |")
    lines.append("")
    path = path or LEADERBOARD_PATH
    path.write_text("\n".join(lines), encoding="utf-8")
    console.print(f"[green]wrote[/green] {path}")

if __name__ == "__main__":
    from src.evaluate import build_rows
    from src.matrix import load

    data = build_rows(load())
    render_terminal(data)
    render_markdown(data)
