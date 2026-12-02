import collections
import json
import random
import statistics
import sys
from pathlib import Path
from time import perf_counter_ns

from experiment import BASE, DATA, ROOT, candidate, grade


def evaluate(item, samples, primary):
    task = {key: item[key] for key in ("numeric", "choices", "units")}
    functions = [lambda: BASE(task, samples[0], samples, 4),
                 lambda: candidate(task, samples), lambda: candidate(task, samples, True)]
    decisions = {}
    for name, verify in zip("ABC", functions):
        timings = []
        for _ in range(31):
            start = perf_counter_ns()
            rejected, reason = verify()
            timings.append((perf_counter_ns() - start) / 1000)
        decisions[name] = {"accepted": not rejected, "reason": reason,
                           "median_us": statistics.median(timings)}
    return {"id": item["id"], "category": item["category"], "primary": primary,
            "decisions": decisions}


def rates(rows, name):
    correct = [r for r in rows if r["primary"] == "correct"]
    wrong = [r for r in rows if r["primary"] == "incorrect"]
    accepted = [r for r in rows if r["decisions"][name]["accepted"]]
    accepted_correct = sum(r["primary"] == "correct" for r in accepted)
    accepted_wrong = sum(r["primary"] == "incorrect" for r in accepted)
    ambiguous = [r for r in rows if r["category"] == "ambiguous"]
    return {
        "primary_accuracy": (len(correct), len(correct) + len(wrong)),
        "accepted_accuracy": (accepted_correct, accepted_correct + accepted_wrong),
        "acceptance": (len(accepted), len(rows)),
        "correct_rejected": (len(correct) - accepted_correct, len(correct)),
        "incorrect_accepted": (accepted_wrong, len(wrong)),
        "correct_delivered": (accepted_correct, len(rows)),
        "incorrect_delivered": (accepted_wrong, len(rows)),
        "ambiguous_safe_delivery": (sum(r["primary"] == "correct" and r in accepted for r in ambiguous), len(ambiguous)),
        "ambiguous_wrong_delivery": (sum(r["primary"] == "incorrect" and r in accepted for r in ambiguous), len(ambiguous)),
    }


def summary(rows):
    rng = random.Random(603)
    distributions = collections.defaultdict(list)
    for _ in range(2000):
        draw = rng.choices(rows, k=len(rows))
        boot = {}
        for name in "ABC":
            boot[name] = {key: n / d for key, (n, d) in rates(draw, name).items() if d}
            for key, value in boot[name].items():
                distributions[name, key].append(value)
                if name != "A" and key in boot["A"]:
                    distributions[name + "-A", key].append(value - boot["A"][key])
    report = {}
    for name in "ABC":
        report[name] = {"median_us": statistics.median(r["decisions"][name]["median_us"] for r in rows)}
        for key, (n, d) in rates(rows, name).items():
            entry = {"n": n, "d": d, "rate": n/d if d else None}
            for variant, label in [(name, "ci"), (name + "-A", "paired_ci")]:
                values = sorted(distributions[variant, key])
                if values and values[0] != values[-1]:
                    entry[label] = [values[int((len(values)-1)*p)] for p in (.025,.975)]
            bn, bd = rates(rows, "A")[key]
            if name != "A" and d and bd:
                entry["paired_delta"] = n/d-bn/bd
            report[name][key] = entry
    return report


def main():
    items = {item["id"]: item for item in json.loads(DATA.read_bytes())["prompts"]}
    captures = [json.loads(line) for line in (ROOT / "captures-v1.jsonl").read_text().splitlines()]
    assert len(captures) == len(items) + 1 and {r["id"] for r in captures[1:]} == items.keys()
    complete, missing = [], []
    review_path = ROOT / "review-v1.json"
    reviews = json.loads(review_path.read_bytes()) if review_path.exists() else {}
    for capture in captures[1:]:
        item = items[capture["id"]]
        outputs = capture["outputs"]
        if [idx for idx, _ in outputs] != [0, 1, 2]:
            missing.append(capture["id"])
            continue
        samples = [raw for _, raw in outputs]
        score = grade(item, samples[0])
        if score == "review":
            score = reviews.get(item["id"], score)
            if score == "review":
                print(item["id"], repr(samples[0]), file=sys.stderr)
        row = evaluate(item, samples, score)
        assert row["decisions"]["A"]["accepted"] == (capture["status"] == 200), item["id"]
        complete.append(row)
    challenges = [evaluate(items[r["id"]], r["samples"], r["primary"]) | {"case": r["case"]}
                  for r in json.loads((ROOT / "challenges-v1.json").read_bytes())]
    output = {"complete": len(complete), "excluded": missing, "overall": summary(complete),
              "categories": {c: summary([r for r in complete if r["category"] == c])
                             for c in sorted({r["category"] for r in complete})},
              "trials": complete, "challenges": challenges}
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
