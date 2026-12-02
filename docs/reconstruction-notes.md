# Reconstruction record

Date: 2026-09-20. Authority: user-supplied 120-page PDF, *Build a Hybrid SLM+LLM Router That Proves Its Own Savings - in 90 Minutes*. The user explicitly requested reconstructing the documented project before adding improvements.

## Active baseline

Restored the PDF's executable behavior, including the original parser, cache signature, Groq-only large-tier dispatch, CLI, random-control rounding, flat answer-matrix schema, replay settings, report wording, and plotting behavior. The verifier, statistical formulas, system prompt, generation settings, and success criterion retain the document's design.

Only PDF line wrapping, source whitespace, and some comments/docstrings differ in presentation. The PDF does not supply a full pyproject file or all 80 authored questions; the project metadata and completed authoring exercise are identified in README/data documentation. The `.gitignore` additionally excludes local `archive/` and `tmp/` preservation materials. These are not runtime features.

| Active module | PDF pages |
|---|---|
| config.py | 10–15 |
| pricing.py | 16–18 |
| cache.py | 19–21 |
| tiers.py | 23–29 |
| grader.py | 32–38 |
| build_dataset.py | 44–49 |
| calibrate.py | 51–55 |
| verifier.py | 58–62 |
| matrix.py | 65–70 |
| strategies.py | 72–80 |
| stats.py | 82–86 |
| evaluate.py | 88–95 |
| report.py | 95–103 |
| plot.py | 103–106 |
| main.py | 106–110 |

The optional ideas on page 120 are not implemented.

## Preservation

`archive/openrouter-adaptation-2026-09-20/` contains the previous source, tests, docs, data, output (including cache and Grok benchmark), README, package metadata, dependency lock, PowerShell wrapper, and configuration template. The existing Python environment and installed Ollama runtime were retained. The active `.env` was reset to a blank Groq template; no API secret was copied into the archive.

The active source contains no OpenRouter adapter, separate live router, synthetic demo, enhanced provenance schema, extra CLI flags, or added test suite. Earlier 22-test claims apply to the archived adaptation, not this reconstructed baseline.

## Verification performed without model calls

- All 15 source modules compile.
- Compared executable source lines in order with extracted PDF code listings, ignoring source whitespace, comments and docstrings: no unmatched executable lines across the 15 modules. This is a transcription check, not a claim that source files are byte-identical to a PDF.
- Guide grader regression: 11/11 pass.
- Guide verifier smoke checks: 11/11 pass.
- Guide statistics smoke output matches its displayed values.
- Guide pricing smoke output matches its displayed values.
- Dataset rebuilt in memory equals the saved UTF-8 dataset; all 20 supplied JSON examples match every supplied field.
- Smoke selections 3/6/12/120 match the documented difficulty counts.
- Temporary offline fixtures exercised matrix build/save/load, strategy scoring, cache persistence, report/PNG creation, Groq model dispatch, and missing-key exit. Fixtures were confined to `tmp/reconstruction-check/`; they are not model measurements or a new application feature.
- Current config reports Qwen 3.5 4B locally, GPT-OSS-120B as the large tier, strictness 4, and a missing Groq key.
- Active `output/` remains empty. Real calibration and the benchmark have not run under this reconstruction.

Installed versions retained from page 1: Python 3.12; ollama 0.6.2 (Python client), groq 1.6.0, python-dotenv 1.2.2, rich 15.0.0, matplotlib 3.11.1, numpy 2.5.2. The installed Ollama server version is separate from the Python client version. No new runtime dependency was installed.

## Known printed-guide limitations retained, not silently fixed

1. The live `ask` command always collects extra samples and omits their cost from its printed total. The offline cascade correctly accounts for samples at levels 4–5.
2. The random control rounds its mean into a boolean vector; its reported accuracy is correspondingly rounded. Synthetic controls receive no confidence interval or McNemar test.
3. The parser accepts any prefix starting with `answer` and skips empty final markers. The guide's original normalization and numeric/word-boundary grading remain intact.
4. The simple cache key does not capture every generation setting; changing such settings requires deliberate cache management/prompt-version changes. The cache stores original costs/timings, not fresh billing on hits.
5. The report's `savings = 1 - LLM-call-rate` wording assumes uniform per-query hosted cost, whereas the actual savings calculation uses receipt costs. Its error-coverage 'ceiling' is not generally a dollar-optimal bound with an imperfect LLM. The oracle is call-budget based, not dollar-budget based. These qualifications belong in interpretation; printed report code has been preserved.
6. Calibration is separate and prints a failed gate rather than automatically preventing `all`. Request spacing and maximum concurrency are declared but not applied by the printed sequential runner.
7. There is no added protection against replaying results after dataset/config changes. No Git commit has been created. The guide's hash stamp remains present.
8. Original output/report/plot names are preserved; there is no added evaluation.json export or synthetic-demo command.

Potential corrections require a separate change after this baseline is established. The next pending step is the user's new Groq API key, followed by calibration and a fresh benchmark using the documented model.
