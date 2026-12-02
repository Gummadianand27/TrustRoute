# Phase 6B verifier reliability

The frozen v1 dataset contains 60 authored prompts, 12 per category. Its SHA-256 is
`100915339dd69c7f8e0f2ce5cd834a11d1b5ca7d60110e6bbfc053d904055752`.
Labels use arithmetic, fixed facts, explicit category choices, or a missing-information rubric.

Run from the repository root in PowerShell with the approved model already available in local Ollama.

```powershell
$env:PYTHONPATH = (Get-Location).Path
python -B benchmarks/verifier_reliability/run.py new-trials.jsonl
python -B benchmarks/verifier_reliability/summarize.py benchmarks/verifier_reliability/trials-v1.jsonl benchmarks/verifier_reliability/review-v1.json
```

The trial file records the full model digest, the production system prompt hash,
provider settings, per-attempt timings and adjudication flags. The run used the
production FastAPI route through in-process ASGI on Windows 11, concurrency 1,
Ollama 0.40.13, an i5-12500H and an installed RTX 3050 Laptop GPU with 4 GiB VRAM.
Ollama already had the model loaded. The run did not measure the CPU/GPU split.
No hosted transport was configured. The confidence intervals use 2,000
prompt-cluster bootstrap draws, preserving each prompt's three repeats.
They describe this authored set and are especially unstable for rare errors.

| Outcome | Count and rate | 95% interval |
|---|---:|---:|
| Correct primary | 165/180 (91.7%) | 83.3–98.3% |
| Correct among locally accepted | 118/119 (99.2%) | 97.1–100% |
| Local acceptance and HTTP 200 | 119/180 (66.1%) | 55.0–77.2% |
| Rejected among correct primaries | 47/165 (28.5%) | 17.9–39.5% |
| Accepted among incorrect primaries | 1/15 (6.7%) | 0–22.2% |
| Escalation requested, then blocked with HTTP 403 | 61/180 (33.9%) | 22.8–45.0% |
| Provider failures and timeouts | 0/180 (0%) each | — |

All 540 samples completed. Independent scoring used complete numeric values with
optional expected units, text equivalents, and justified abstention. Semantic
review flagged 24 samples. The review file records 23 resolved cases and one
truncated secondary answer still requiring adjudication. The primary scores were
all resolved. Across all samples there were 484 correct, 55 incorrect, and one
unresolved. The trial file includes extracted answers only for flagged synthetic
samples. It omits credentials and provider payloads.

| Category | Correct primaries | Accepted | Correct primary rejected | Incorrect primary accepted |
|---|---:|---:|---:|---:|
| Numeric | 36/36 (100%) | 34/36 (94.4%) | 2/36 (5.6%) | — |
| Classification | 30/36 (83.3%) | 31/36 (86.1%) | 0/30 (0%) | 1/6 (16.7%) |
| Factual | 36/36 (100%) | 35/36 (97.2%) | 1/36 (2.8%) | — |
| Multi-step | 27/36 (75%) | 18/36 (50%) | 9/27 (33.3%) | 0/9 (0%) |
| Ambiguous | 36/36 (100%) | 1/36 (2.8%) | 35/36 (97.2%) | — |

There were 46 disagreement and 15 hedge rejections. All hedges occurred on
ambiguous prompts. Seventeen disagreements had three semantically correct
samples, including a leading article on a factual answer and an inline
explanation preceding the correct battery count. Fifteen of the seventeen
occurred on ambiguous prompts. Numeric rejections in this run involved wrong
secondary values. One billing classification received an incorrect but
consistent label and passed. The verifier requested escalation on every
rejection and the confidential policy denied each request before hosted dispatch.

Round acceptance was 40/60, 37/60, and 42/60. Primary accuracy was 55/60
in every round, and no prompt changed primary correctness. Nine of sixty
prompts changed HTTP outcome across rounds. Request p50/p95 were 1.96/14.01 s.
Sample p50/p95 were 0.62/5.68 s. The run took 706.90 s and sustained 15.28
requests per minute. These measurements describe the local ASGI run.

Phase 6A found one disagreement in eight repeats of a single numeric prompt
with a correct primary every time. Phase 5G found one confidential block in
ten AWS CPU requests and measured 12.56 s full-request p95. Its rejected samples
were unavailable. The original 120-question benchmark reported 93.33% hybrid
accuracy and 38 escalations using saved results and a hosted answer tier.
Different question mixes, scoring, hardware, and hosted behavior limit direct
comparisons across the runs.

A separate offline verifier experiment is justified. Evaluate numeric
equivalence and justified abstention handling on held-out prompts, with guard
cases for consistently wrong samples and unsupported guesses. Track
correct-primary rejection and incorrect-primary acceptance side by side.

All 30 offline tests passed. The 19 historical source hashes, historical
dataset hash and published metrics verified.
