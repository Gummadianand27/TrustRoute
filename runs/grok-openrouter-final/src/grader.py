"""Deterministic exact-match grading.

Inputs:  raw model output plus an item's gold answer.Outputs: a boolean verdict, with no model in the loop."""

from __future__ import annotations

import re
import math
import unicodedata

from src.config import ANSWER_PREFIX

_NUMBER_RE = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
_WS_RE = re.compile(r"\s+")
_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_ORPHAN_THINK_RE = re.compile(r"^.*?</think>", re.DOTALL | re.IGNORECASE)

# Typographic punctuation folded to its ASCII equivalent, keyed by code point.
# Written as ordinals rather than literal characters on purpose: a curly quote
# copied through a PDF, a terminal or an editor can silently arrive as a
# straight one, which turns the replacement into a no-op that fails quietly.
_PUNCT_FOLD = {
    0x2018: "'",  # left single quotation mark
    0x2019: "'",  # right single quotation mark / apostrophe
    0x201C: '"',  # left double quotation mark
    0x201D: '"',  # right double quotation mark
    0x2013: "-",  # en dash
    0x2014: "-",  # em dash
}

def strip_thinking(text: str) -> str:
    """Remove reasoning blocks that leaked into the visible answer."""
    text = _THINK_RE.sub(" ", text)
    if "</think>" in text.lower():
        text = _ORPHAN_THINK_RE.sub(" ", text)
    return text.strip()

def extract_answer(text: str) -> str:
    """Pull the value off the final 'Answer: X' line."""
    text = strip_thinking(text)
    if not text:
        return ""

    marker = ANSWER_PREFIX.lower().rstrip(":")
    best = None
    for line in text.splitlines():
        stripped = line.strip().lstrip("*# ").strip()
        match = re.match(rf"{re.escape(marker)}\s*\*{{0,2}}\s*:\s*\*{{0,2}}\s*(.*)$", stripped, re.I)
        if match:
            best = match.group(1)
    if best is not None:
        return best.strip()

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else ""

def normalize(text: str) -> str:
    """Lowercase, fold unicode punctuation, drop noise, collapse whitespace."""
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(_PUNCT_FOLD)
    text = text.lower().strip()
    text = text.strip("`*_ ")
    text = re.sub(r"[.,;:!?]+$", "", text)
    return _WS_RE.sub(" ", text).strip()

def _as_number(text: str) -> float | None:
    """Parse a bare numeric value, tolerating thousands separators and $/%."""
    cleaned = text.strip().strip("$%").replace(",", "").strip()
    try:
        value = float(cleaned)
        return value if math.isfinite(value) else None
    except ValueError:
        return None

def _numbers_in(text: str) -> list[float]:
    """Every number appearing in a span of text, commas removed."""
    out: list[float] = []
    for raw in _NUMBER_RE.findall(text):
        value = _as_number(raw)
        if value is not None:
            out.append(value)
    return out

def grade(raw_output: str, gold: str) -> bool:
    """True when the model's answer matches the gold answer."""
    answer = extract_answer(raw_output)
    if not answer:
        return False

    gold_norm = normalize(gold)
    answer_norm = normalize(answer)
    if not gold_norm:
        return False

    gold_number = _as_number(gold_norm)
    if gold_number is not None:
        candidates = _numbers_in(answer_norm)
        if not candidates:
            return False
        return any(abs(candidate - gold_number) < 1e-9 for candidate in candidates)

    if answer_norm == gold_norm:
        return True

    pattern = r"(?<!\w)" + re.escape(gold_norm) + r"(?!\w)"
    return re.search(pattern, answer_norm) is not None
def format_ok(raw_output: str, choices: list[str] | None, numeric: bool) -> bool:
    """Cheap structural check: did the answer even take the required shape?"""
    answer = normalize(extract_answer(raw_output))
    if not answer:
        return False
    if numeric:
        return bool(_numbers_in(answer))
    if choices:
        return any(
            re.search(r"(?<!\w)" + re.escape(normalize(c)) + r"(?!\w)", answer)
            for c in choices
        )
    return True

if __name__ == "__main__":
    regressions = [
        ("no", "Answer: Now, Sunil is taller", False),
        ("no", "Answer: I don't know", False),
        ("yes", "Answer: Yesterday it rained", False),
        ("42", "Answer: The answer is 142", False),
    ]
    positives = [
        ("no", "Answer: no", True),
        ("42", "Answer: 42", True),
        ("42", "The result is 42.\nAnswer: 42 apples", True),
        ("1234", "Answer: 1,234", True),
        ("billing", "Answer: Billing", True),
        ("18", "<think>let me add 9+9</think>\nAnswer: 18", True),
        ("18", "<think>unclosed reasoning\nAnswer: 18", True),
    ]

    failures = 0
    for gold, output, expected in regressions + positives:
        got = grade(output, gold)
        ok = got == expected
        failures += not ok
        flag = "ok  " if ok else "FAIL"
        print(f"{flag} gold={gold!r:12} out={output!r:48} -> {got} (want {expected})")

    print()
    if failures:
        raise SystemExit(f"{failures} grader test(s) failed")
    print(f"all {len(regressions) + len(positives)} grader tests passed")
