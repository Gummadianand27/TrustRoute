"""OpenRouter text completions with provider-reported cost, never an estimated bill."""
from __future__ import annotations

import json
import math
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from src.config import OPENROUTER_API_KEY, OPENROUTER_BASE_URL, require_provider_key


def _request(payload: dict) -> dict:
    request = Request(
        OPENROUTER_BASE_URL + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}", "Content-Type": "application/json"},
        method="POST",
    )
    for attempt in range(5):
        try:
            with urlopen(request, timeout=120) as response:
                return json.load(response)
        except HTTPError as exc:
            status = exc.code
            exc.close()
            if (status == 429 or 500 <= status < 600) and attempt < 4:
                time.sleep(min(2 ** attempt, 16))
                continue
            hint = {401: "Check OPENROUTER_API_KEY.", 402: "Add OpenRouter credits or raise the key's spending limit.",
                    403: "Check model access and account restrictions.", 404: "Check LLM_MODEL.",
                    429: "Rate limit reached; retry later."}.get(status, "Check model availability and request parameters.")
            # Do not echo upstream bodies, request objects, or authorization headers.
            raise RuntimeError(f"OpenRouter HTTP {status}. {hint}") from None
        except (URLError, TimeoutError):
            raise RuntimeError("Cannot reach OpenRouter. Check network access and retry; no key was logged.") from None
    raise RuntimeError("OpenRouter retry limit reached")


def call_openrouter(model: str, query: str, max_tokens: int, temperature: float) -> dict:
    from src.tiers import _messages
    require_provider_key("openrouter")
    started = time.perf_counter()
    response = _request({"model": model, "messages": _messages(query),
                         "max_tokens": max_tokens, "temperature": temperature, "stream": False})
    latency = time.perf_counter() - started
    choices = response.get("choices")
    if response.get("error") or not choices or choices[0].get("error"):
        raise RuntimeError("OpenRouter returned a completion error; it was not cached")
    usage = response.get("usage") or {}
    counts = [usage.get("prompt_tokens"), usage.get("completion_tokens")]
    if any(type(value) is not int or value < 0 for value in counts):
        raise RuntimeError("OpenRouter returned invalid token usage; refusing to record it")
    cost = usage.get("cost")
    if type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0:
        raise RuntimeError("OpenRouter returned no valid usage.cost; refusing to estimate or record zero cost")
    answer = choices[0].get("message", {}).get("content")
    if answer is not None and not isinstance(answer, str):
        raise RuntimeError("OpenRouter returned non-text content")
    return {
        "answer": answer or "", "in_tok": counts[0], "out_tok": counts[1],
        "cost_usd": float(cost), "cost_source": "openrouter_usage",
        "latency_s": latency, "server_s": 0.0, "server_s_available": False,
        "model": response.get("model") or model, "provider": "openrouter",
        "upstream_provider": response.get("provider"), "generation_id": response.get("id"),
        "finish_reason": choices[0].get("finish_reason"), "usage": usage,
    }
