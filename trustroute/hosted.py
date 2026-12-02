"""Explicitly approved, single-provider OpenRouter transport."""
import os
import re
from dataclasses import dataclass

import httpx

from .budget import dollars
from .providers import messages, result
from .resilience import Failure

GROK = "x-ai/grok-4.6"
URL = "https://openrouter.ai/api/v1/chat/completions"


@dataclass(frozen=True)
class HostedSettings:
    provider_slug: str
    reported_provider: str
    max_attempt_usd: str

    def __post_init__(self):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*(?:/[a-z0-9][a-z0-9-]*)?", self.provider_slug):
            raise ValueError("Expected an approved OpenRouter provider slug")
        if not self.reported_provider.strip() or dollars(self.max_attempt_usd) <= 0:
            raise ValueError("Expected an approved provider name and positive cost estimate")


def available():
    return bool(os.environ.get("OPENROUTER_API_KEY", "").strip())


def complete(query, settings, timeout, transport):
    payload = dict(
        model=GROK, messages=messages(query), stream=False, temperature=0, max_tokens=320,
        provider=dict(only=[settings.provider_slug], order=[settings.provider_slug],
                      allow_fallbacks=False, require_parameters=True),

    )
    response = transport(payload, timeout)
    response.raise_for_status()
    data = response.json()
    if data.get("provider") != settings.reported_provider:
        raise Failure("hosted_destination_unverified")
    try:
        actual = dollars(data["usage"]["cost"])
    except (KeyError, TypeError, ValueError):
        raise Failure("hosted_usage_unavailable") from None
    return data, actual


def answer(data, actual):
    choice = data["choices"][0]
    if data.get("error") or choice.get("error"):
        raise Failure("unexpected_provider")
    selected = result(choice["message"]["content"], GROK, "llm")
    selected["cost_usd"] = float(actual)
    return selected


def post(payload, timeout):
    return httpx.post(
        URL, json=payload, timeout=timeout, trust_env=False, follow_redirects=False,
        headers={"Authorization": "Bearer " + os.environ["OPENROUTER_API_KEY"]},
    )
