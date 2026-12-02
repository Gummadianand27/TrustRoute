# Dataset changelog

## 2026-09-19 - initial implementation, before live calibration

The guide supplies 20 complete authored examples and asks the reader to complete the remainder. All supplied query/gold pairs are preserved verbatim. The other 60 items were authored for this implementation; they are not represented as the unpublished original dataset.

Preserved example IDs: `cls-01`, `cls-02`, `cls-03`, `cls-04`, `ext-01`, `ext-04`, `ext-05`, `ext-10`, `cnv-01`, `cnv-08`, `ari-01`, `ari-07`, `fac-01`, `fac-05`, `sen-07`, `fmt-01`, `fmt-08`, `med-01`, `med-06`, `med-08`.

Counts: 12 classification, 12 extraction, 10 conversion, 10 arithmetic, 12 factual, 8 sentiment/priority, 8 formatting, 8 multi-step. Difficulty: 72 easy and 8 medium. The builder adds 22 medium and 18 hard GSM8K items.

The guide mentions three ambiguous classification items but does not give their final rewrites; the new classification items use unambiguous billing, account, technical, and shipping requests. No items have been changed in response to measured model outcomes. At initial authoring, calibration and dataset freeze were pending credentials and a local model.


## 2026-09-20 - document reconstruction

No questions, gold answers, IDs, order, or difficulty labels were changed. The earlier OpenRouter/Grok run is preserved in the archive. The active project now restores the PDF code with Groq/GPT-OSS-120B; its calibration and benchmark await a new Groq key. The 20 printed examples and deterministic 40-item GSM8K selection were rechecked. In-memory rebuilding produces the saved dataset unchanged.
