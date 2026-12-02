"""Central configuration for the SLM+LLM router.

Inputs:  environment variables from .env (GROQ_API_KEY, optional overrides).
Outputs: model IDs, tier settings, filesystem paths, and the verifier
         strictness grid that generates the deferral curve."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Explicit location keeps .env loading independent of the working directory.
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

def _force_utf8_console() -> None:
    """Stop Windows cp1252 consoles crashing on model output."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

_force_utf8_console()

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
OUTPUT_DIR = Path(os.getenv("ROUTER_OUTPUT_DIR", str(ROOT_DIR / "output"))).resolve()
QUERIES_PATH = DATA_DIR / "queries.json"
CACHE_PATH = OUTPUT_DIR / "cache.sqlite"
LEADERBOARD_PATH = OUTPUT_DIR / "leaderboard.md"
CURVE_PATH = OUTPUT_DIR / "deferral_curve.png"
RESULTS_PATH = OUTPUT_DIR / "results.json"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip().lower()
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

# The big model. $0.15 in / $0.60 out per 1M, 131K context.
LLM_MODEL = os.getenv("LLM_MODEL", "x-ai/grok-4.6" if LLM_PROVIDER == "openrouter" else "openai/gpt-oss-120b")

# SLM_PROVIDER selects the cheap tier.
#   "ollama" -> local model, $0 marginal API cost.
#   "groq"   -> openai/gpt-oss-20b. No local install, but only 2x cheaper.
SLM_PROVIDER = os.getenv("SLM_PROVIDER", "ollama").strip().lower()

SLM_OLLAMA_MODEL = os.getenv("SLM_OLLAMA_MODEL", "qwen3.5:4b")
SLM_GROQ_MODEL = os.getenv("SLM_GROQ_MODEL", "openai/gpt-oss-20b")
OLLAMA_HOST = os.getenv("OLLAMA_HOST") or None

SLM_MAX_TOKENS = int(os.getenv("SLM_MAX_TOKENS", "160"))
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "320"))
TEMPERATURE = 0.0

SELF_CONSISTENCY_K = int(os.getenv("SELF_CONSISTENCY_K", "3"))
SELF_CONSISTENCY_TEMP = 0.7
# Each level escalates on a superset of the level below, so escalation rate is
# monotonic in strictness.
#   0  never escalate                      -> the all_slm floor
#   1  escalate on empty/unparseable output
#   2  + escalate when the answer fails its item's format constraint
#   3  + escalate on hedging language
#   4  + escalate when self-consistency samples disagree
#   5  always escalate                     -> the baseline ceiling
STRICTNESS_LEVELS = [0, 1, 2, 3, 4, 5]

HEADLINE_STRICTNESS = int(os.getenv("HEADLINE_STRICTNESS", "4"))

ANSWER_PREFIX = "Answer:"
SYSTEM_PROMPT = (
    "You are a concise assistant. Think briefly, then give the shortest "
    "correct answer.\n"
    f"You MUST end your reply with a final line of the form '{ANSWER_PREFIX} <answer>'.\n"
    "The answer must be the bare value only - no units unless asked, no "
    "explanation, no punctuation at the end."
)

PROMPT_VERSION = "v1"

MAX_CONCURRENCY = 2
REQUEST_SPACING_S = 2.1

if SLM_PROVIDER not in {"ollama", "groq"}:
    raise SystemExit("SLM_PROVIDER must be ollama or groq")
if LLM_PROVIDER not in {"groq", "openrouter"}:
    raise SystemExit("LLM_PROVIDER must be groq or openrouter")
if HEADLINE_STRICTNESS not in STRICTNESS_LEVELS:
    raise SystemExit("HEADLINE_STRICTNESS must be between 0 and 5")
if SELF_CONSISTENCY_K < 1 or min(SLM_MAX_TOKENS, LLM_MAX_TOKENS) < 1:
    raise SystemExit("Sample count and token limits must be positive")

def require_provider_key(provider: str) -> None:
    if provider == "groq":
        name, key = "GROQ_API_KEY", GROQ_API_KEY
    elif provider == "openrouter":
        name, key = "OPENROUTER_API_KEY", OPENROUTER_API_KEY
    else:
        raise ValueError(f"Unknown hosted provider: {provider}")
    if not key or not key.strip():
        raise SystemExit(f"{name} is not set. Add it to the project's .env file.")


def llm_key_available() -> bool:
    key = OPENROUTER_API_KEY if LLM_PROVIDER == "openrouter" else GROQ_API_KEY
    return bool(key and key.strip())


def require_keys() -> None:
    """Require only credentials used by the configured tiers."""
    require_provider_key(LLM_PROVIDER)
    if SLM_PROVIDER == "groq":
        require_provider_key("groq")

def slm_label() -> str:
    """Human-readable name of the active small tier, for tables and logs."""
    if SLM_PROVIDER == "ollama":
        return f"{SLM_OLLAMA_MODEL} (local)"
    return f"{SLM_GROQ_MODEL} (groq)"

if __name__ == "__main__":
    print(f"root          : {ROOT_DIR}")
    print(f"llm tier      : {LLM_MODEL}")
    print(f"llm provider  : {LLM_PROVIDER}")
    print(f"slm tier      : {slm_label()}")
    print(f"slm provider  : {SLM_PROVIDER}")
    print(f"strictness    : {STRICTNESS_LEVELS} (headline={HEADLINE_STRICTNESS})")
    print(f"groq key      : {'set' if GROQ_API_KEY else 'MISSING'}")
    print(f"openrouter key: {'set' if OPENROUTER_API_KEY else 'MISSING'}")
