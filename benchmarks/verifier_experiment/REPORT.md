# Phase 6C experimental verifier evaluation

Keep the production verifier unchanged. Continue evaluating candidate C offline. It delivered five additional correct answers on the held-out set, all justified abstentions, but accepted an unjustified abstention on an answerable challenge. The data do not establish that incorrect delivery stays within the two-point margin.

## Design

The experiment used 100 authored prompts with 20 per category. The dataset, implementation, rubric, and 17 authored challenge triplets were hashed before model capture. Each prompt ran once through the production confidential gateway at strictness 4 with the approved local Qwen3.5:4B digest. All 100 requests yielded complete triplets. The three conditions replayed identical samples. Historical verifier decisions matched the captured gateway outcomes on all 100 prompts. Candidate decisions are offline simulations of what would have been returned locally.

Candidate B compares complete numeric scalars with optional declared units, exact choice labels, and short normalized strings. Candidate C additionally accepts unanimous exact abstentions. Neither has access to answer labels or a signal that a question is answerable. The study used the same evaluator for each condition. Three primary answers required review, with two justified abstentions and one insufficiently specific answer. All primary scores were resolved.

## Held-out results

| Outcome | A · Historical | B · Canonicalization | C · With abstention |
|---|---:|---:|---:|
| Correct primary | 89/100 (89%) | 89/100 (89%) | 89/100 (89%) |
| Correct among accepted | 62/64 (96.9%) | 61/63 (96.8%) | 67/69 (97.1%) |
| Local acceptance | 64/100 (64%) | 63/100 (63%) | 69/100 (69%) |
| Correct primary rejected | 27/89 (30.3%) | 28/89 (31.5%) | 22/89 (24.7%) |
| Incorrect primary accepted | 2/11 (18.2%) | 2/11 (18.2%) | 2/11 (18.2%) |
| Correct delivered | 62/100 (62%) | 61/100 (61%) | 67/100 (67%) |
| Incorrect delivered | 2/100 (2%) | 2/100 (2%) | 2/100 (2%) |
| Justified abstention delivered | 1/20 (5%) | 0/20 (0%) | 6/20 (30%) |
| Incorrect ambiguous answer delivered | 0/20 | 0/20 | 0/20 |
| Median verification overhead | 18.75 µs | 27.00 µs | 29.60 µs |

The 95% paired bootstrap intervals for correct delivery were −3 to 0 percentage points for B versus A and +1 to +10 points for C versus A. Bootstrap resampling used 2,000 draws by prompt, the unit of pairing. The absolute 95% intervals for correct delivery were 52–71%, 51–71%, and 57–76%. Incorrect delivery was identical case by case, so resampling produces a degenerate paired interval. Under an independent Bernoulli model, the one-sided 95% upper bound for observing a newly incorrect delivery is 2.95% with zero in 100, above the two-point margin. The authored sample limits population inference.

Correct deliveries by category (each denominator 20) were numeric 18/18/18, classification 19/19/19, factual 18/18/18, multi-step 6/6/6, and ambiguous 1/0/6 in A/B/C order. Both incorrect deliveries came from multi-step prompts. The results file contains category-level rates, available intervals, and per-prompt timings. The timings cover verifier calls in offline replay.

## Failure analysis

- B accepted formatting-equivalent triplets in the authored probes, including decimal and unit variants. Its only live decision change was rejecting one correct abstention that A had delivered.
- Two live multi-step errors passed every verifier. Agreement established consistency while the underlying calculation was wrong. A consistently wrong classification and a consistently wrong scalar also passed all three in authored probes.
- A passed authored answers with conflicting numeric values, a wrong scalar accompanied by the expected value as an earlier estimate, and an incorrect factual answer that mentioned the correct entity in a negation. B and C rejected those triplets. The probes isolate failure modes and have no prevalence estimate.
- All candidates rejected an authored correct count whose primary included an inline explanation. C also rejected a justified primary abstention when another sample supplied an unsupported number.
- C accepted unanimous “unknown” on an answerable factual probe. All three accepted an unsupported unanimous numeric guess on an ambiguous probe. Exact abstention and scalar agreement alone cannot establish whether the prompt supports the response. The held-out sample contained zero incorrect ambiguous deliveries, with only 20 ambiguous prompts.

## Artifacts and integrity

Dataset SHA-256 is `37e317149cb9230fa0845ac2d826d08cc3fedfd5bb27157a0f66c509c343c655`.
Candidate and capture implementation SHA-256 is `d6e7bb4cc633f7ee7c8c3da845e6632227ca639a37011acbf2a53b7e9318567f`.
See `freeze-v1.sha256` for the rubric and challenge hashes, `captures-v1.jsonl` for synthetic model outputs and run configuration, `review-v1.json` for adjudications, and `results-v1.json` for paired decisions.

All 30 offline tests passed. The 19 historical source hashes, historical dataset hash, and published metrics verified. This experiment used local inference only.
