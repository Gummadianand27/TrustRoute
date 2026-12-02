# SLM+LLM router leaderboard

- items: **120**
- dataset: `sha256:65ceda1e0a89 git:UNCOMMITTED`
- small tier: `qwen3.5:4b (local)`
- large tier: `x-ai/grok-4.6`
- large-tier provider: `openrouter`
- headline operating point: verifier strictness **4**

## Pre-registered criterion

> Supported iff the lower bound of the 95% CI on quality retention is >= 0.90 while the LLM-call rate is <= 0.20.

**NOT MET** - retention 0.949 (95% CI 0.907-0.983), LLM-call rate 32%

## Strategies

| strategy | accuracy | 95% CI | cost (USD) | savings | LLM rate | retention | McNemar p |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline (LLM) | 98.3% | 96%–100% | $0.34038 | 0.0% | 100% | 1.000 | 1.000 |
| all SLM | 71.7% | 63%–80% | $0.00000 | 100.0% | 0% | 0.729 | 0.000 |
| random@32% | 80.2% | - | $0.10770 | 68.4% | 32% | 0.815 | - |
| oracle@32% | 98.3% | 96%–100% | $0.09680 | 71.6% | 28% | 1.000 | 1.000 |
| cascade s4 k3 | 93.3% | 88%–98% | $0.11065 | 67.5% | 32% | 0.949 | 0.031 |

The random row is an expectation over 1,000 draws, not a realised per-item vector, so a confidence interval and a paired p-value are not defined for it.

## Deferral sweep

| strictness | LLM rate | accuracy | cost (USD) | verifier precision | verifier recall |
|---:|---:|---:|---:|---:|---:|
| 0 | 0% | 71.7% | $0.00000 | 0% | 0% |
| 1 | 0% | 71.7% | $0.00000 | 0% | 0% |
| 2 | 0% | 71.7% | $0.00000 | 0% | 0% |
| 3 | 0% | 71.7% | $0.00000 | 0% | 0% |
| 4 | 32% | 93.3% | $0.11065 | 74% | 82% |
| 5 | 100% | 98.3% | $0.34038 | 28% | 100% |

## Error-coverage cost reference

The guide's error-coverage reference sends every SLM error to the LLM and uses the SLM elsewhere. It includes paid-SLM cost on retained items. This is an answer-key reference, not a universal savings ceiling: the LLM can also be wrong, and equal aggregate accuracy need not require fixing every SLM error.

Compare cascade savings alongside accuracy; exceeding this cost reference alone does not show that routing is better.

| traffic slice | n | SLM accuracy | SLM error rate | error-cover savings | cascade savings | cascade accuracy |
|---|---:|---:|---:|---:|---:|---:|
| easy only | 72 | 96% | 4% | 94% | 98% | 97% |
| easy + medium | 102 | 81% | 19% | 82% | 77% | 96% |
| full evaluated mix | 120 | 72% | 28% | 72% | 67% | 93% |
| hard only | 18 | 17% | 83% | 17% | 15% | 78% |

## Accuracy by difficulty

| bucket | n | SLM | LLM | gap |
|---|---:|---:|---:|---:|
| easy | 72 | 96% | 100% | +4% |
| medium | 30 | 47% | 100% | +53% |
| hard | 18 | 17% | 89% | +72% |

## Reading this table

Controls match the headline LLM-call budget, not necessarily dollar cost. For a free SLM, savings = 1 - (selected LLM token cost / all-LLM token cost). This equals 1 - call rate only when per-query LLM costs are equal. The random and oracle policies choose a tier up front; the cascade also pays for its SLM work and any self-consistency samples on escalated items. The oracle uses at most the call budget and may make fewer calls.

The local tier's $0 is marginal API cost; hardware and electricity are excluded. OpenRouter calls use the API-reported usage.cost, including billed reasoning and any provider cache discount; Groq calls use the configured token-price table. Cached calls retain original token costs and timing. Inference latency includes SDK queueing/retries but excludes deliberate inter-request pacing.

## Latency and paired accuracy differences

| strategy | p50 seconds | max seconds | accuracy delta vs LLM | paired 95% CI |
|---|---:|---:|---:|---:|
| baseline (LLM) | 6.37 | 22.48 | +0.0% | +0.0% to +0.0% |
| all SLM | 1.08 | 25.27 | -26.7% | -35.0% to -19.2% |
| oracle@32% | - | - | +0.0% | +0.0% to +0.0% |
| cascade s4 k3 | 3.02 | 68.84 | -5.0% | -9.2% to -1.7% |
