"""Explicit synthetic fixtures for offline QA, isolated from measured outputs."""
from __future__ import annotations
import json
from pathlib import Path

from src.config import OUTPUT_DIR
from src.matrix import build_record, load_items, provenance


def make_records() -> list[dict]:
    """Fabricate known edge cases. These are NOT responses from either model."""
    records = []
    for index, item in enumerate(load_items()):
        correct = f"Answer: {item['gold']}"
        wrong = "Answer: -987654321" if item["numeric"] else "Answer: zzz_invalid_zzz"
        mode = index % 12
        if item["difficulty"] == "easy":
            mode = 0 if mode < 10 else mode - 8
        elif item["difficulty"] == "hard":
            mode = mode % 5 + 1

        def fake_slm(_query, sample=0):
            answer = correct
            if mode == 1:
                answer = ""
            elif mode == 2:
                answer = "Answer: unavailable"
            elif mode == 3:
                answer = "I'm not sure.\n" + wrong
            elif mode == 4:
                answer = wrong if sample == 0 else correct
            elif mode == 5:
                answer = wrong  # Confidently wrong and consistent: must pass some checks.
            return dict(answer=answer, in_tok=80, out_tok=12, cost_usd=0.0,
                        latency_s=1.2 + sample * .1, server_s=1.1,
                        model="synthetic:slm", tier="slm", cached=False)

        def fake_llm(_query):
            return dict(answer=wrong if index % 29 == 0 else correct,
                        in_tok=140 + index, out_tok=20 + index % 30,
                        cost_usd=((140 + index) * .15 + (20 + index % 30) * .60) / 1e6,
                        latency_s=.4 + (index % 4) * .1, server_s=.08,
                        model="synthetic:llm", tier="llm", cached=False)

        records.append(build_record(item, slm_fn=fake_slm, llm_fn=fake_llm))
    meta = provenance()
    meta.update(synthetic=True, slm_label="synthetic:slm (fabricated)",
                llm_model="synthetic:llm (fabricated)")
    for record in records:
        record["provenance"] = meta
    return records


def run(directory: Path | None = None) -> None:
    from src.evaluate import build_rows
    from src.report import render_markdown, render_terminal
    from src.plot import draw
    directory = directory or OUTPUT_DIR / "demo"
    directory.mkdir(parents=True, exist_ok=True)
    records = make_records()
    data = build_rows(records)
    (directory / "results.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    (directory / "evaluation.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    render_terminal(data)
    render_markdown(data, directory / "leaderboard.md")
    draw(data, directory / "deferral_curve.png")


if __name__ == "__main__":
    run()
