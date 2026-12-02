import collections
import json
import math
import random
import statistics
import sys
from pathlib import Path
from hashlib import sha256


def rate(rows, numerator, denominator):
    eligible = [row for row in rows if denominator(row)]
    return sum(numerator(row) for row in eligible), len(eligible)


def percentile(values, p):
    return sorted(values)[math.ceil(len(values) * p) - 1]


def metrics(rows):
    scored = lambda r: r["primary"] in ("correct", "incorrect")
    correct = lambda r: r["primary"] == "correct"
    incorrect = lambda r: r["primary"] == "incorrect"
    accepted = lambda r: r["escalated"] is False
    rejected = lambda r: r["escalated"] is True
    return {
        "primary_accuracy": rate(rows, correct, scored),
        "accepted_accuracy": rate(rows, correct, lambda r: accepted(r) and scored(r)),
        "acceptance": rate(rows, accepted, lambda r: True),
        "correct_primary_rejection": rate(rows, rejected, correct),
        "incorrect_primary_acceptance": rate(rows, accepted, incorrect),
        "escalation_requested": rate(rows, rejected, lambda r: True),
        "policy_block": rate(rows, lambda r: bool(r["policy_block_reason"]), lambda r: True),
        "provider_failure": rate(rows, lambda r: bool(r["provider_failure"]), lambda r: True),
        "provider_timeout": rate(rows, lambda r: bool(r["timeout_count"]), lambda r: True),
    }


def intervals(groups):
    rng = random.Random(621)
    values = collections.defaultdict(list)
    for _ in range(2000):
        rows = [row for group in rng.choices(groups, k=len(groups)) for row in group]
        for key, (n, d) in metrics(rows).items():
            if d:
                values[key].append(n / d)
    return {key: [percentile(v, .025), percentile(v, .975)] for key, v in values.items()
            if min(v) != max(v)}


def summarize(rows):
    groups = collections.defaultdict(list)
    for row in rows:
        groups[row["id"]].append(row)
    latencies = [r["ms"] for r in rows]
    samples = [a["ms"] for r in rows for a in r["attempts"] if "correctness" in a]
    scores = collections.Counter(a["correctness"] for r in rows for a in r["attempts"] if "correctness" in a)
    return dict(
        rates={k: dict(count=n, denominator=d, percent=100*n/d if d else None)
               for k, (n, d) in metrics(rows).items()},
        prompt_cluster_ci_95=intervals(list(groups.values())),
        status=collections.Counter(r["status"] for r in rows),
        reasons=collections.Counter(r["escalation_reason"] for r in rows if r["escalation_reason"]),
        samples=scores,
        primary_review=sum(r["primary"] == "review" for r in rows),
        varying_status=sum(len({r["status"] for r in g}) > 1 for g in groups.values()),
        request_ms=[statistics.median(latencies), percentile(latencies, .95)],
        sample_ms=[statistics.median(samples), percentile(samples, .95)] if samples else [],
        all_correct_disagreement=[f"{r['id']}/{r['trial']}" for r in rows
                                  if r["escalation_reason"] == "disagree"
                                  and [a.get("correctness") for a in r["attempts"]] == ["correct"] * 3],
    )


def main():
    records = [json.loads(line) for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()]
    if records[-1]["kind"] != "complete":
        raise SystemExit("Run is incomplete.")
    rows = records[1:-1]
    expected = records[0]["trials"]
    dataset = Path(__file__).with_name("prompts-v1.json").read_bytes()
    if sha256(dataset).hexdigest() != records[0]["dataset_sha256"]:
        raise SystemExit("Dataset digest does not match this run.")
    counts = collections.Counter((row["id"], row["trial"]) for row in rows)
    required = {(item["id"], trial) for item in json.loads(dataset)["prompts"]
                for trial in range(1, expected + 1)}
    if set(counts) != required or set(counts.values()) != {1}:
        raise SystemExit("Unexpected or incomplete prompt repeats.")
    reviews = {}
    if len(sys.argv) > 2:
        decisions = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        reviews = {(entry["id"], entry["trial"], entry["sample"]): entry["verdict"]
                   for entry in decisions}
    for row in rows:
        for attempt in row["attempts"]:
            key = (row["id"], row["trial"], attempt["sample"])
            if attempt.get("correctness") == "review" and key in reviews:
                attempt["correctness"] = reviews[key]
        row["primary"] = next((a["correctness"] for a in row["attempts"]
                               if a["sample"] == 0 and "correctness" in a), None)
    report = summarize(rows)
    report["wall_s"] = records[-1]["wall_s"]
    report["rpm"] = 60 * len(rows) / report["wall_s"]
    report["review_decisions"] = len(reviews)
    report["varying_primary_correctness"] = sum(
        len({r["primary"] for r in rows if r["id"] == prompt}) > 1
        for prompt in {r["id"] for r in rows})
    report["categories"] = {c: summarize([r for r in rows if r["category"] == c])
                            for c in sorted({r["category"] for r in rows})}
    report["rounds"] = {i: metrics([r for r in rows if r["trial"] == i])
                        for i in sorted({r["trial"] for r in rows})}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
