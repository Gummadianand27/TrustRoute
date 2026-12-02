# Approved Grok/OpenRouter rerun

**Completed:** all 120 hosted answers and 360 local responses are saved. See
`output/final-report.md` for the final result: 67.5% modeled serving savings,
93.3% router accuracy versus 98.3% for all-Grok. No additional collection is needed.

This directory is an isolated copy of the earlier OpenRouter adaptation. Its
`src/*.py` files are byte-identical to the archived source; the Groq reconstruction
at the project root remains unchanged. The same frozen 120 questions are used.

Configuration: local Qwen3.5:4b, hosted x-ai/grok-4.6 via OpenRouter, requested
160/320 output tokens, three local samples, verifier strictness 4. This directory
started without a cache. Only calls made during this rerun are reused on resume.
Credentials are in the ignored local `.env`, not the report or manifest.

## Verify published results offline

Install the root `requirements-lock.txt` into a Python 3.12 virtual environment.
From this directory, run:

```powershell
& '..\..\.venv\Scripts\python.exe' verify_results.py
```

This verifies source and dataset hashes and recomputes accuracy, escalation counts,
and costs from the published response matrix. No key, Ollama server, private
archive, or SQLite cache is required. It does not make API requests or rewrite
the published results.

## Collect a new run (optional; may incur API charges)

Copy `.env.example` to `.env` in this directory, fill in your own OpenRouter key,
and start Ollama with `qwen3.5:4b` installed. The example selects OpenRouter
explicitly and puts new results in ignored `output/new-run/`. From this directory:

```powershell
& '..\..\.venv\Scripts\python.exe' -u launch.py all
```

`launch.py` adds a pooled HTTP client, bounded network-connection retries and sanitized diagnostics to
the archived CLI, without changing generation or routing settings. Successful
responses are cached. Provider errors are not fabricated, scored, or cached as
successful answers. OpenRouter returned capacity errors during the first session
and the transport encountered connection resets during the resumed session.

The optional `prefill_local.py` collects local samples while the hosted provider
recovers. `prefill_hosted.py` collects only hosted answers and stops after three
consecutive provider-unavailable responses. These independent collections can
run in parallel; run `launch.py all` afterward to assemble the cached matrix.

## Historical full audit

`final_report.py` is retained as the original collection-machine audit, **not a
fresh-clone command**. It depends on the private historical archive and SQLite
caches intentionally excluded from Git. Use `verify_results.py` for the public
offline reproduction path. The original audit requires all 120 genuine answers from each tier. It checks
source integrity and protected original outputs, audits grading, and separates
benchmark collection costs from modeled router serving costs. Its output is
`output/final-report.md`, with machine-readable `output/final-summary.json`.
The published files already exist and describe the completed campaign.
