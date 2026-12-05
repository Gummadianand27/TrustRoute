"""Verify published headline metrics offline; no keys, cache, or archive needed."""
import hashlib
import json
import math
from pathlib import Path

from src.grader import grade
from src.verifier import should_escalate

HERE = Path(__file__).resolve().parent


def manifest_path(base, name):
    """Resolve recorded Windows or POSIX relative separators on either host."""
    return base / name.replace("\\", "/")


def verify():
    def read(name):
        return json.loads((HERE / name).read_text(encoding="utf-8"))

    manifest = read("run-manifest.json")
    for name, digest in manifest["source_sha256"].items():
        assert hashlib.sha256(manifest_path(HERE, name).read_bytes()).hexdigest() == digest, name
    assert hashlib.sha256((HERE / "data/queries.json").read_bytes()).hexdigest() == manifest["dataset_sha256"]
    records = read("output/results.json")
    items = read("data/queries.json")
    summary = read("output/final-summary.json")
    assert len(records) == len(items) == 120
    assert len({r["id"] for r in records}) == 120
    assert {r["id"] for r in records} == {i["id"] for i in items}
    assert len({r["llm_generation_id"] for r in records}) == 120
    references = {i["id"]: i for i in items}
    baseline = router = escalations = 0
    total_cost = routed_cost = 0.0
    for r in records:
        item = references[r["id"]]
        assert r["gold"] == item["gold"] and r["query"] == item["query"]
        assert r["llm_provider"] == "openrouter"
        assert r["llm_cost_source"] == "openrouter_usage"
        assert len(r["samples"]) == 3
        escalate, _ = should_escalate(item, r["slm_answer"], r["samples"], 4)
        baseline += bool(grade(r["llm_answer"], item["gold"]))
        router += bool(grade(r["llm_answer"] if escalate else r["slm_answer"], item["gold"]))
        escalations += escalate
        total_cost += r["llm_cost"]
        routed_cost += r["llm_cost"] if escalate else 0
    actual = dict(n=len(records), original_grader_accuracy=router / len(records),
                  baseline_original_grader_accuracy=baseline / len(records),
                  savings=1 - routed_cost / total_cost, baseline_recorded_cost=total_cost,
                  router_modeled_cost=routed_cost, escalation_count=escalations)
    for key, value in actual.items():
        assert math.isclose(value, summary[key], rel_tol=1e-10, abs_tol=1e-10), key
    assert (router, baseline, escalations) == (112, 118, 38)
    print(json.dumps(actual, indent=2))
    print("PASS: published source/dataset hashes and headline metrics verified offline.")
    print("This verifies saved evidence, not account billing or future model responses.")


if __name__ == "__main__":
    verify()
