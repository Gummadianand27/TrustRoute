# Understanding the final results

Prepared for review before GitHub publication and the September 24, 2026 résumé deadline. This guide changes documentation only. No new model calls, tuning, or source changes were needed.

## The result to remember

On the frozen 120-question evaluation, local Qwen3.5:4b with a verifier and Grok 4.6 fallback reduced modeled API serving cost by **67.5%**. It answered **112/120 correctly (93.3%)**, compared with **118/120 (98.3%)** when every question went to Grok. This is a measured cost/accuracy tradeoff: six fewer correct answers for lower hosted cost.

The [final report](../runs/grok-openrouter-final/output/final-report.md) is the detailed evidence. Its [machine-readable summary](../runs/grok-openrouter-final/output/final-summary.json) and [per-question results](../runs/grok-openrouter-final/output/results.json) support the figures. Results completed September 22 in New York, September 23 in UTC.

## What the program does

SLM means small language model; LLM here means the larger hosted model. The local model tries each question first. The verifier decides whether its answer looks acceptable or should be sent to the hosted model. Sending it onward is called escalation or fallback.

```mermaid
flowchart TD
    Q[120 questions] --> S[Local Qwen: three samples per question]
    S --> V[Verifier: empty, format, hedging, disagreement]
    V -->|Accept: 82 questions| A[Use primary local answer]
    V -->|Escalate: 38 questions| G[Grok 4.6 through OpenRouter]
    A --> R[Final answers: 112 correct, 8 incorrect]
    G --> R
```

At strictness 4, the verifier checks for an empty answer, supported format violations, uncertainty phrases, and disagreement among extracted local answers. The primary sample uses temperature 0; two extra samples use 0.7. Three matching answers are evidence of consistency, not proof of correctness. This is not a majority-vote system: disagreement triggers fallback, and acceptance returns the primary answer.

The **verifier** chooses a route without seeing the correct reference answer. The **grader** compares the resulting answer with the reference afterward. Confusing these would make the benchmark look as if the router knew answers in advance; it does not.

## Follow the 120 questions

| Route | Questions | Correct | Incorrect |
|---|---:|---:|---:|
| Accepted locally | 82 | 76 | 6 |
| Sent to Grok | 38 | 36 | 2 |
| Total | 120 | 112 | 8 |

The local model alone scored 86/120 under the original grader. Fallback raised the final score to 112/120. It recovered useful accuracy but did not reach the all-Grok result of 118/120.

For example, the local answer to a train leaving at 14:20 and travelling 95 minutes was 16:15 instead of 15:55. The verifier accepted it. A useful interview explanation is: “A model can be consistently wrong, so agreement is an imperfect confidence signal.” Two escalated questions also received incorrect hosted answers under the saved reference labels; fallback is not infallible either. The report preserves a wording ambiguity in one of those questions instead of removing it to improve the score.

## What each number means

| Metric | Calculation | Meaning |
|---|---|---|
| Router accuracy | 112 / 120 = 93.3% | Fraction of final answers marked correct |
| Baseline accuracy | 118 / 120 = 98.3% | Score when every question uses Grok |
| Accuracy difference | 93.3% − 98.3% = −5 percentage points | Six fewer correct answers |
| Quality retention | 112 / 118 = 94.9% | Router accuracy divided by baseline accuracy |
| Hosted-call rate | 38 / 120 = 31.7% | Fraction requiring Grok |
| Avoided hosted calls | 82 / 120 = 68.3% | Fraction handled locally |
| API cost reduction | 1 − 0.110648 / 0.340384 = 67.5% | Reduction in summed hosted response costs |

The 68.3% avoided-call figure and 67.5% cost reduction differ because questions have different token costs. Fewer calls do not necessarily mean proportionally fewer dollars. The generated root Groq leaderboard contains an oversimplified closing explanation of this relationship; its per-question cost totals are the relevant accounting.

## Why collecting the benchmark cost more than serving with the router

To compare approaches fairly on these questions, the benchmark collected **120 Grok answers and 360 local samples**. It needed Grok's answer even for a question the router would accept locally, so it could measure the all-Grok baseline.

- Successful Grok receipts from collection total **$0.340384**.
- Selecting only the 38 escalated questions gives **$0.110648** in modeled router serving cost.
- Their difference is **$0.229736**. Offline evaluation does not incur a second charge of $0.110648.

This is a replay comparison using real responses and receipts, not a production deployment with a separately measured monthly bill. Interrupted calls without returned receipts are not independently reconciled against the account balance. Local hardware and electricity are outside the API cost metric. A free allowance affects what you pay out of pocket; it is different from a token-price cost comparison.

## How strong is the evidence?

The dataset contains 72 easy, 30 medium, and 18 hard questions. It includes 20 examples printed in the tutorial, 60 authored exercise-completion questions, and 40 GSM8K questions. These are evaluation questions, not training examples: no model was trained or fine-tuned here.

This final run is a fresh collection on previously evaluated questions, so it measures replication on that set. It does not establish performance on every future workload. That is a normal scope for a student prototype when stated clearly.

The original grader gives the headline scores. A stricter whole-answer audit, with a reviewed “Pacific Ocean”/“Pacific” alias, also gives 112/120 for the router and 118/120 for Grok. It gives 85/120 for local-only, rather than the original grader's 86/120. An unfinished local response was falsely accepted by the original grader; that question escalated, so the router headline was unaffected. The audit itself is not a universal semantic judge.

The bootstrap accuracy interval is **88.3%–97.5%**: resampling this small benchmark produces a range of estimates. It does not guarantee future production accuracy. Quality retention is 94.9%, with an interval of 90.7%–98.3%.

The tutorial's joint criterion requires a retention interval lower bound of at least 90% **and** a hosted-call rate of at most 20%. This run passes the first condition and misses the second (31.7%). Therefore the criterion is **not met**, and neither 85% savings nor unchanged accuracy has been demonstrated.

Recorded median latency was 6.37 seconds for all-Grok and 3.02 seconds for the router including local samples and fallback. These are run-specific stored timings, affected by local hardware and network conditions, not a service-level guarantee.

## Keep the different implementations separate

| Location | Purpose | Hosted model | Router accuracy | Savings |
|---|---|---|---:|---:|
| Root `src/` and `output/` | Faithful tutorial reconstruction | GPT-OSS-120B through Groq | 95.0% | 53.1% |
| `archive/openrouter-adaptation-2026-09-20/` | Historical adaptation | Grok 4.6 through OpenRouter | 94.2% | 69.6% |
| `runs/grok-openrouter-final/` | Final approved fresh rerun discussed here | Grok 4.6 through OpenRouter | 93.3% | 67.5% |
| `experiments/audit_v1/` | Separate prompt/verifier experiment on a different evaluation | GPT-OSS-120B through Groq | See its own report | Do not combine with these figures |

**Groq is a provider; Grok is a model family.** GPT-OSS-120B is the tutorial's hosted model. Grok 4.6 is the later approved alternative. The earlier 69.6% and fresh 67.5% results differ because responses and associated costs can change across runs. Use the fresh run consistently in the headline.

## Read the code in this order

For the final result, read the source inside `runs/grok-openrouter-final/`, not just the root reconstruction:

1. [Verifier](../runs/grok-openrouter-final/src/verifier.py): understand exactly why a question escalates.
2. [Router](../runs/grok-openrouter-final/src/router.py): trace local generation, verification, and hosted fallback.
3. [Grader](../runs/grok-openrouter-final/src/grader.py): distinguish answer extraction and scoring from routing.
4. [Evaluator](../runs/grok-openrouter-final/src/evaluate.py): connect saved answers to accuracy, costs, and comparisons.
5. [Report generator](../runs/grok-openrouter-final/final_report.py): inspect receipt checks, grading audit, and provenance validation.

Start with one accepted question and one escalated question in the saved results. Trace each through these functions and explain why its cost and accuracy enter the totals. This can be done offline without buying more credits.

## A concise explanation for an interview

“I implemented and evaluated a tutorial-based hybrid language-model router. It first uses a local Qwen model and checks answer format, uncertainty, and agreement across three samples. Uncertain cases go to Grok through OpenRouter. On a 120-question benchmark, it reduced modeled API serving cost by 67.5%, with 93.3% accuracy versus 98.3% for the all-Grok baseline. I also audited grading errors and documented where consistent but incorrect local answers escaped the verifier.”

Be ready to answer these questions:

- **Why use three local samples?** Disagreement provides an escalation signal, at the cost of additional local computation and latency.
- **Why call Grok for all 120 during evaluation?** To obtain an all-Grok comparator; ordinary routed serving would use the 38 selected calls.
- **What is the largest weakness?** Agreement does not establish factual correctness; six incorrect local answers were accepted.
- **What did you build versus learn from the tutorial?** Describe the implemented system, experiments, debugging, and audits; credit the tutorial architecture in the README.
- **What would you improve next?** Test targeted verifier changes against untouched questions and compare cost, accuracy, and latency together. Treat this as proposed work, not an achieved result.

Proposed résumé bullet, after reviewing and understanding the evidence:

> Implemented and evaluated a hybrid Qwen/Grok router on 120 questions, reducing modeled API serving cost by 67.5% while achieving 93.3% accuracy versus a 98.3% all-Grok baseline.

## Preparation for September 24

1. **First review:** Read this guide and the final report. Practice the cost calculation and trace two questions through the verifier. Explain the eight errors without looking at notes.
2. **September 23:** Prepare the repository for review: make both configurations explicit, verify offline reproduction instructions, select safe result artifacts, check secret exclusions, and include dataset attribution. Keep the purchased tutorial PDF out of the public repository. Rotate keys previously pasted into chat before publishing. No new benchmark is needed for the current claim.
3. **September 24:** Review the public-facing README and chosen artifacts, publish after approval, and add the measured résumé bullet. Rehearse the short explanation and the five questions above.

Publication and résumé submission remain separate next steps; this documentation pass does not push anything to GitHub.
