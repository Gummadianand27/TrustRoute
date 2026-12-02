"""On-disk response cache.

Inputs:  a call signature (tier, model, prompt version, query, sample index).
Outputs: the stored call result, or None.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from typing import Any

from src.config import (
    CACHE_PATH, PROMPT_VERSION, SYSTEM_PROMPT, SLM_PROVIDER, OLLAMA_HOST,
    SLM_MAX_TOKENS, LLM_MAX_TOKENS, TEMPERATURE, SELF_CONSISTENCY_TEMP,
    LLM_PROVIDER, OPENROUTER_BASE_URL,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    key     TEXT PRIMARY KEY,
    payload TEXT NOT NULL
)
"""

def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(CACHE_PATH)
    conn.execute(_SCHEMA)
    return conn

def make_key(tier: str, model: str, query: str, sample: int = 0) -> str:
    """Build the cache key."""
    # Generation changes and provider switches must not reuse stale responses.
    raw = json.dumps({
        "tier": tier, "model": model, "version": PROMPT_VERSION,
        "system": SYSTEM_PROMPT, "sample": sample, "query": query,
        "provider": SLM_PROVIDER if tier == "slm" else LLM_PROVIDER,
        "llm_endpoint": OPENROUTER_BASE_URL if tier == "llm" and LLM_PROVIDER == "openrouter" else None,
        "host": OLLAMA_HOST if tier == "slm" and SLM_PROVIDER == "ollama" else None,
        "max_tokens": SLM_MAX_TOKENS if tier == "slm" else LLM_MAX_TOKENS,
        "temperature": SELF_CONSISTENCY_TEMP if tier == "slm" and sample else TEMPERATURE,
    }, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def get(key: str) -> dict[str, Any] | None:
    """Return a cached call result, or None on a miss."""
    with closing(_connect()) as conn:
        row = conn.execute("SELECT payload FROM calls WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else None

def put(key: str, payload: dict[str, Any]) -> None:
    """Store a call result."""
    with closing(_connect()) as conn, conn:
        conn.execute(
            "INSERT OR REPLACE INTO calls (key, payload) VALUES (?, ?)",
            (key, json.dumps(payload)),
        )

def stats() -> dict[str, int]:
    """Row count, for the run summary."""
    with closing(_connect()) as conn:
        (count,) = conn.execute("SELECT COUNT(*) FROM calls").fetchone()
    return {"entries": count}

if __name__ == "__main__":
    key = make_key("test", "demo-model", "what is 2+2")
    put(key, {"answer": "4", "in_tok": 10, "out_tok": 2})
    print(f"key      : {key[:16]}...")
    print(f"round trip: {get(key)}")
    print(f"miss      : {get('nonexistent-key')}")
    print(f"stats     : {stats()}")
