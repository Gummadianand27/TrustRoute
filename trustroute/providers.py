"""Local provider clients with explicit process configuration."""
import os

import httpx

QWEN = "qwen3.5:4b"
OLLAMA = os.environ.get("TRUSTROUTE_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
SYSTEM = (
    "You are a concise assistant. Think briefly, then give the shortest "
    "correct answer.\nYou MUST end your reply with a final line of the form "
    "'Answer: <answer>'.\nThe answer must be the bare value only - no units "
    "unless asked, no explanation, no punctuation at the end."
)


def messages(query):
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": query}]


def ready():
    response = httpx.get(f"{OLLAMA}/api/tags", timeout=2, trust_env=False)
    response.raise_for_status()
    return any(row["model"] in (QWEN, f"{QWEN}:latest")
               for row in response.json()["models"])


def call_slm(query, sample=0, *, timeout):
    response = httpx.post(
        f"{OLLAMA}/api/chat", timeout=timeout, trust_env=False,
        json=dict(model=QWEN, messages=messages(query), stream=False, think=False,
                  options=dict(temperature=0.7 if sample else 0, num_predict=160)),
    )
    response.raise_for_status()
    return result(response.json()["message"]["content"], QWEN, "slm")


def result(answer, model, tier):
    if not isinstance(answer, str):
        raise ValueError("Invalid provider response")
    # Legacy router requires these internal fields. The gateway measures its own time.
    return dict(answer=answer, model=model, tier=tier, cost_usd=0, latency_s=0, server_s=0)
