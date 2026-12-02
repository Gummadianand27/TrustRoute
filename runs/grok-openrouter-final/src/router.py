"""Live routing using the same verifier and accounting as offline replay."""
from __future__ import annotations

from src.config import HEADLINE_STRICTNESS, SELF_CONSISTENCY_K
from src.grader import extract_answer
from src.tiers import call_llm, call_slm
from src.verifier import DISAGREE, should_escalate


def route_query(query: str, *, strictness: int = HEADLINE_STRICTNESS,
                numeric: bool = False, choices: list[str] | None = None) -> dict:
    if not query.strip():
        raise ValueError("query cannot be empty")
    if strictness not in range(6):
        raise ValueError("strictness must be between 0 and 5")
    slm = call_slm(query)
    calls = [slm]
    samples = [slm["answer"]]
    if strictness >= DISAGREE:
        for index in range(1, SELF_CONSISTENCY_K):
            extra = call_slm(query, sample=index)
            calls.append(extra)
            samples.append(extra["answer"])
    escalate, reason = should_escalate(
        {"numeric": numeric, "choices": choices}, slm["answer"], samples, strictness
    )
    llm = call_llm(query) if escalate else None
    if llm is not None:
        calls.append(llm)
    final = llm if llm is not None else slm
    return {
        "query": query, "answer": extract_answer(final["answer"]),
        "slm": slm, "llm": llm, "samples": samples, "calls": calls,
        "escalated": escalate, "reason": reason, "strictness": strictness,
        "cost_usd": sum(c["cost_usd"] for c in calls),
        "latency_s": sum(c["latency_s"] for c in calls),
        "server_s": sum(c["server_s"] for c in calls),
        "new_call_cost_usd": sum(c["cost_usd"] for c in calls if not c.get("cached", False)),
    }
