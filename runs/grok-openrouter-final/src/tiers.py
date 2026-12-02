"""The two model tiers, behind one identical interface.

Inputs:  a query string.
Outputs: {answer, in_tok, out_tok, cost_usd, latency_s, server_s, model, tier}
"""

from __future__ import annotations

import time
from threading import Lock
from typing import Any

from src import cache
from src.config import (
    GROQ_API_KEY, LLM_MAX_TOKENS, LLM_MODEL, OLLAMA_HOST,
    SELF_CONSISTENCY_TEMP, SLM_GROQ_MODEL, SLM_MAX_TOKENS,
    SLM_OLLAMA_MODEL, SLM_PROVIDER, SYSTEM_PROMPT, TEMPERATURE,
    REQUEST_SPACING_S, require_keys, require_provider_key, LLM_PROVIDER,
)
from src.pricing import calculate_cost_usd, rates_for

_groq_client = None
_ollama_client = None
_request_lock = Lock()
_last_request = None


def _pace_groq() -> None:
    """Space outbound Groq requests; cached calls do not pass through here."""
    global _last_request
    with _request_lock:
        now = time.perf_counter()
        if _last_request is not None:
            time.sleep(max(0.0, REQUEST_SPACING_S - (now - _last_request)))
        _last_request = time.perf_counter()

def _groq() -> Any:
    """Lazily build the Groq client so importing this module needs no key."""
    global _groq_client
    if _groq_client is None:
        require_provider_key("groq")
        from groq import Groq
        _groq_client = Groq(api_key=GROQ_API_KEY, max_retries=4, timeout=120.0)
    return _groq_client

def _ollama() -> Any:
    global _ollama_client
    if _ollama_client is None:
        from ollama import Client
        _ollama_client = Client(host=OLLAMA_HOST, timeout=300.0)
    return _ollama_client

def _messages(query: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": query},
    ]

def call_groq(model: str, query: str, max_tokens: int, temperature: float) -> dict[str, Any]:
    """One Groq chat completion, with token counts and server-side timing."""
    rates_for(model)  # Fail before spending tokens on an unpriced model.
    client = _groq()
    _pace_groq()
    started = time.perf_counter()
    response = client.chat.completions.create(
        model=model,
        messages=_messages(query),
        temperature=temperature,
        max_tokens=max_tokens,
    )
    latency = time.perf_counter() - started

    usage = response.usage
    if usage is None:
        raise RuntimeError("Groq returned no token usage; refusing to record an unknown cost as zero")
    in_tok = usage.prompt_tokens or 0
    out_tok = usage.completion_tokens or 0
    server_s = float(getattr(usage, "total_time", 0.0) or 0.0)

    return {
        "answer": response.choices[0].message.content or "",
        "in_tok": in_tok,
        "out_tok": out_tok,
        "cost_usd": calculate_cost_usd(model, in_tok, out_tok),
        "latency_s": latency,
        "server_s": server_s,
        "model": model,
    }

def call_ollama(model: str, query: str, max_tokens: int, temperature: float) -> dict[str, Any]:
    """One local Ollama chat call."""
    started = time.perf_counter()
    response = _ollama().chat(
        model=model,
        messages=_messages(query),
        think=False,
        options={"temperature": temperature, "num_predict": max_tokens},
    )
    latency = time.perf_counter() - started

    in_tok = response.prompt_eval_count or 0
    out_tok = response.eval_count or 0
    total_duration = response.total_duration or 0

    return {
        "answer": response.message.content or "",
        "in_tok": in_tok,
        "out_tok": out_tok,
        "cost_usd": 0.0,
        "latency_s": latency,
        "server_s": total_duration / 1e9,
        "model": f"local:{model}",
    }
def _cached(tier: str, model: str, query: str, sample: int, produce) -> dict[str, Any]:
    """Return a cached call if present, otherwise produce and store one."""
    key = cache.make_key(tier, model, query, sample)
    hit = cache.get(key)
    if hit is not None:
        hit["cached"] = True
        return hit
    result = produce()
    result["tier"] = tier
    result["cached"] = False
    cache.put(key, result)
    return result

def call_llm(query: str) -> dict[str, Any]:
    """The expensive tier, selected independently of the small tier."""
    if LLM_PROVIDER == "openrouter":
        from src.openrouter import call_openrouter
        produce = lambda: call_openrouter(LLM_MODEL, query, LLM_MAX_TOKENS, TEMPERATURE)
    else:
        produce = lambda: call_groq(LLM_MODEL, query, LLM_MAX_TOKENS, TEMPERATURE)
    return _cached(
        "llm", LLM_MODEL, query, 0,
        produce,
    )

def call_slm(query: str, sample: int = 0) -> dict[str, Any]:
    """The cheap tier. Local Ollama by default, Groq gpt-oss-20b in tier D."""
    temperature = TEMPERATURE if sample == 0 else SELF_CONSISTENCY_TEMP
    if SLM_PROVIDER == "groq":
        model = SLM_GROQ_MODEL
        produce = lambda: call_groq(model, query, SLM_MAX_TOKENS, temperature)
    else:
        model = SLM_OLLAMA_MODEL
        produce = lambda: call_ollama(model, query, SLM_MAX_TOKENS, temperature)

    return _cached("slm", model, query, sample, produce)

def preflight() -> None:
    """Fail early with actionable messages instead of deep inside a long run."""
    if SLM_PROVIDER == "groq":
        require_provider_key("groq")
        rates_for(SLM_GROQ_MODEL)
    if SLM_PROVIDER == "ollama":
        try:
            response = _ollama().list()
        except Exception as exc:  # noqa: BLE001 - message quality matters here
            raise SystemExit(
                f"Cannot reach Ollama at {OLLAMA_HOST or 'http://localhost:11434'}: {exc}\n"
                "Start it with: ollama serve\n"
                f"Then pull the model: ollama pull {SLM_OLLAMA_MODEL}\n"
                "No Ollama at all? Run with SLM_PROVIDER=groq to use gpt-oss-20b instead."
            ) from exc
        models = {m.model for m in response.models}
        if SLM_OLLAMA_MODEL not in models and f"{SLM_OLLAMA_MODEL}:latest" not in models:
            raise SystemExit(f"Ollama model is not installed. Run: ollama pull {SLM_OLLAMA_MODEL}")
if __name__ == "__main__":
    from src.config import require_keys, slm_label

    require_keys()
    preflight()
    question = "A shop sells pens at 12 rupees each. What do 7 pens cost?"

    print(f"slm tier: {slm_label()}")
    slm = call_slm(question)
    print(f"  answer   : {repr(slm['answer'])[:90]}")
    print(f"  tokens   : in={slm['in_tok']} out={slm['out_tok']}")
    print(f"  cost     : ${slm['cost_usd']:.8f}")
    print(f"  latency  : {slm['latency_s']:.2f}s (server {slm['server_s']:.2f}s)")

    print("\nllm tier: " + str(LLM_MODEL))
    llm = call_llm(question)
    print(f"  answer   : {repr(llm['answer'])[:90]}")
    print(f"  tokens   : in={llm['in_tok']} out={llm['out_tok']}")
    print(f"  cost     : ${llm['cost_usd']:.8f}")
    print(f"  latency  : {llm['latency_s']:.2f}s (server {llm['server_s']:.2f}s)")
