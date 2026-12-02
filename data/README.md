# Evaluation dataset

`queries.json` is the ready-to-run, deterministic 120-item dataset. The authored subset is in `authored.json`. See `dataset_changelog.md` for the 20 preserved PDF examples and the 60 completed exercise items.

## Sources

- Tutorial: *Build a Hybrid SLM+LLM Router That Proves Its Own Savings - in 90 Minutes*, DataScienceBrain, supplied PDF, sections 9-10.
- [GSM8K test split](https://raw.githubusercontent.com/openai/grade-school-math/master/grade_school_math/data/test.jsonl).
- [GSM8K repository and MIT license](https://github.com/openai/grade-school-math). The full copyright/license notice is reproduced in `LICENSE-gsm8k`.

Downloaded 2026-09-19. No runtime download is needed. The reconstructed guide code prints the dataset hash in the report; it does not embed enhanced run provenance in each record or reject dataset drift. Keep this dataset fixed for a benchmark.

## Rebuild

```powershell
Invoke-WebRequest 'https://raw.githubusercontent.com/openai/grade-school-math/master/grade_school_math/data/test.jsonl' -OutFile data/_gsm8k_test.jsonl
.\.venv\Scripts\python.exe -m src.build_dataset
```

Raw file SHA-256: `3730d312f6e3440559ace48831e51066acaca737f6eabec99bccb9e4b3c39d14`.

Vendored `queries.json` SHA-256: `65ceda1e0a89f700ee220eff045b2db34435d22193ea6b4386095782d07224ab`.

Selection preserves source order, takes the first 22 items with at most two calculator annotations and first 18 with at least four, skipping nonnumeric golds and three-step items. Original source indices are retained as `gsm-NNNN`. Questions receive only the guide's `Give digits only.` suffix. Gold is the value after `####` with commas removed.

The resulting mix is 72 easy / 30 medium / 18 hard, with 71 numeric golds. This is a checkable-task workload, not evidence about open-ended writing or any particular production traffic. The previous Grok calibration/results are archived. Calibration of the restored Groq/GPT-OSS-120B baseline is pending the new Groq key.
