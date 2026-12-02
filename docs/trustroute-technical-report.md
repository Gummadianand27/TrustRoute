# TrustRoute technical report

## Executive summary

TrustRoute is a local-first inference gateway that checks three Qwen answers at strictness 4 and applies application privacy policy before any hosted dispatch. The original 120-question study achieved **112/120 correct** and **67.49% lower modeled hosted API spend** than serving all questions with Grok. The separate AWS CPU demo validated private deployment and achieved **12.56 s full-request p95** on ten requests. It missed the combined acceptance criterion because one confidential request was blocked. The larger offline studies show why accuracy and delivery must be reported separately. In Phase 6B, **165/180 primaries were correct**, but the gateway delivered **118/180 correct answers**. Experimental candidate C delivered five more correct answers than the historical verifier on 100 held-out triplets. An authored probe exposed unjustified abstention acceptance, so the historical verifier remains the production choice.

## Architecture

```mermaid
flowchart LR
    Client --> API["FastAPI gateway"]
    API --> Auth["API key → application profile"]
    Auth --> Admission["Rate limit → bounded admission"]
    Admission --> Router["Historical Qwen-first router"]
    Router --> Local["Local authorization and resilience"]
    Local --> Qwen["Ollama · Qwen3.5:4B"]
    Router --> Verify["Historical verifier"]
    Verify -->|Accept| Response["Sanitized response"]
    Verify -->|Request escalation| Policy["Hosted authorization and destination checks"]
    Policy -->|Deny| Response
    Policy -->|Allow| Budget["Budget reservation per attempt"]
    Budget --> Hosted["Resilient hosted transport"]
    Hosted --> Response
    API --> Telemetry["Structured events and bounded metrics"]
```

```mermaid
sequenceDiagram
    participant C as Client
    participant G as Gateway
    participant Q as Local Qwen
    participant V as Historical verifier
    participant H as Hosted adapter
    C->>G: POST /v1/infer with API key
    G->>G: Authenticate, select profile, validate and admit
    loop Samples 0, 1, 2 at strictness 4
        G->>Q: Authorized attempt under deadline and breaker
        Q-->>G: Sample or classified failure
    end
    G->>V: Primary and samples
    alt Accepted
        G-->>C: HTTP 200 with primary answer
    else Escalation requested
        G->>G: Check hosted policy and approved destination
        alt Confidential or destination blocked
            G-->>C: HTTP 403 with safe reason
        else Hosted eligible
            G->>G: Check deadline, breaker and budget per attempt
            G->>H: Submit authorized attempt
            H-->>G: Response or classified failure
            G->>G: Reconcile reservation
            G-->>C: Answer or sanitized error
        end
    end
    G->>G: Record outcome, latency and request ID
```

Authentication maps a key verifier to a configured application profile. Rate limits are keyed by that identity. The default admission settings are two active requests, four waiting, five seconds of queue wait, and 60 requests per minute with burst 10. A request holds its permit across sampling, verification, retries, and escalation. Strictness 4 uses temperature 0 for the primary and 0.7 for the two additional samples. The verifier checks emptiness, format, hedging, and normalized-string disagreement in that order. Acceptance returns the primary answer.

Provider resilience owns retries. Defaults are 20 seconds per attempt, a 60-second request deadline, up to three attempts, and a breaker threshold of three with a 30-second cooldown. Transient retries respect remaining time and valid Retry-After guidance. Hosted use requires an authorized profile and verified destination. Each paid attempt requires a reservation, and missing receipts retain exposure in the in-memory ledger. An actual overrun can freeze further reservations. The ledger cannot guarantee an external provider's final bill.

## Evaluation results

### Historical 120-question research benchmark

| Condition | Correct | Hosted requests | Hosted API cost |
|---|---:|---:|---:|
| Local Qwen only | 86/120 (71.67%) | 0/120 | No hosted usage |
| All Grok 4.6 through OpenRouter | 118/120 (98.33%) | 120/120 | $0.340384 in saved successful-call receipts |
| Historical hybrid | 112/120 (93.33%) | 38/120 | $0.110648 modeled from matching receipts |

The hybrid accepted 82/120 locally. The published historical 95% bootstrap interval for hybrid accuracy is 88.3–97.5%. The underlying evaluation captured real Qwen and hosted answers. Offline verification replays saved results under the historical grader.

### Gateway and verifier studies

| Evidence | Population and method | Result |
|---|---|---|
| Gateway regression | 30 offline tests using deterministic fakes | 30 passed, covering parity, authentication, policy, hosted controls, resilience, admission and cancellation |
| Phase 5G | Ten AWS CPU prompts at strictness 4, concurrency 1 | 9/10 correct and accepted locally, 1/10 confidential block |
| Phase 6A | Eight local repeats of the blocked AWS prompt | 8/8 correct primaries, 7/8 accepted, 1/8 disagreement and policy block |
| Phase 6B | 60 authored prompts, three local trials each | 165/180 correct primaries, 118/119 accepted correct, 118/180 correct delivered |
| Phase 6C | 100 held-out prompts, same captured triplet per condition | Historical 62/100 correct delivered, B 61/100, C 67/100 |

Phase 6A reproduced a correct-primary rejection when the three samples included two distinct normalized answers. All three passed the historical numeric grader on that trial. The AWS capture contains HTTP 403 evidence but lacks the rejected triplet and verifier reason, so Phase 6A establishes a plausible mechanism.

Phase 6B accepted 119/180 (66.1%). It rejected 47/165 correct primaries (28.5%) and accepted 1/15 incorrect primaries (6.7%), yielding 1/180 incorrect deliveries. The confidential policy blocked 61/180 (33.9%), comprising 46 disagreements and 15 hedges. There were zero provider failures or timeouts. Correct-primary rejection had a 95% prompt-cluster interval of 17.9–39.5%, and incorrect-primary acceptance had an interval of 0–22.2%. Nine of 60 prompts changed HTTP outcome across repeats. One secondary sample remained unresolved after semantic review. All primaries were scored.

| Phase 6B category | Correct primary | Local acceptance |
|---|---:|---:|
| Numeric | 36/36 | 34/36 |
| Classification | 30/36 | 31/36 |
| Factual | 36/36 | 35/36 |
| Multi-step | 27/36 | 18/36 |
| Ambiguous | 36/36 | 1/36 |

Phase 6B used local Windows in-process ASGI with Ollama, an i5-12500H and an installed RTX 3050 Laptop GPU. The model was already loaded, and the CPU/GPU split was unmeasured. Request p50/p95 were 1.96/14.01 s and sample p50/p95 were 0.62/5.68 s. The 706.90-second run sustained 15.28 requests/min at concurrency 1.

| Phase 6C held-out outcome | A · Historical | B · Canonicalization | C · Abstention-aware |
|---|---:|---:|---:|
| Correct primary | 89/100 | 89/100 | 89/100 |
| Correct among accepted | 62/64 | 61/63 | 67/69 |
| Local acceptance | 64/100 | 63/100 | 69/100 |
| Correct primary rejected | 27/89 | 28/89 | 22/89 |
| Incorrect primary accepted | 2/11 | 2/11 | 2/11 |
| Correct delivered | 62/100 | 61/100 | 67/100 |
| Incorrect delivered | 2/100 | 2/100 | 2/100 |
| Justified abstention delivered | 1/20 | 0/20 | 6/20 |
| Median verifier time | 18.75 µs | 27.00 µs | 29.60 µs |

The paired 95% intervals for correct-delivery change were −3 to 0 points for B and +1 to +10 points for C. All three accepted the same two incorrect multi-step primaries. Candidate C accepted an unjustified abstention in an authored challenge. Zero new incorrect deliveries in 100 live triplets leaves a one-sided 95% upper bound of 2.95% under an independent Bernoulli model, above the experiment's two-point safety margin. Candidate C remains experimental.

These datasets measure different outcomes. The original benchmark measures hybrid correctness with a hosted answer tier, Phase 5G measures a small CPU deployment, Phase 6B measures repeated local gateway outcomes, and Phase 6C isolates verifier effects with paired replay. Their scores should be interpreted separately.

## AWS CPU demonstration

One m6i.xlarge in us-east-1f ran Amazon Linux 2023 with 30 GiB encrypted gp3 storage, IMDSv2, and no security-group ingress. The operator used private Session Manager access. The gateway published to host loopback and Ollama had no published port on the internal Docker network. The gateway's additional bridge permits outbound access subject to network controls. Hosted inference was disabled. Both staging archives and the gateway image archive passed checksum verification.

| Artifact | Recorded SHA-256 |
|---|---|
| Qwen3.5:4B manifest | `2a654d98e6fba55d452b7043684e9b57a947e393bbffa62485a7aac05ee4eefd` |
| Ollama image reference | `93c1376d651a9f1579ee40cc5763852f08b204466371e4bb64bca2a1d8d08e2d` |
| Gateway OCI manifest | `7d1e791460555e71b2c89c2fb3c8f460b3db6fcb1c6f368c858416f06f7916f2` |
| Gateway image config on EC2 | `eee02a5f53876e19c16a2fb271e05d561f4f41479f53beff70630893e4f119b6` |

Unauthenticated inference returned HTTP 401. The authenticated confidential smoke request returned the expected answer locally in 11.72 s. The ten-question harness used strictness 4, concurrency 1 and three samples. It ran through in-process ASGI inside the gateway container, while the smoke test used the host-loopback HTTP endpoint.

| Phase 5G CPU metric | Result |
|---|---:|
| Cold model load / first full request | 5.58 s / 12.56 s |
| Warm p50 / p95 | 6.59 s / 7.92 s |
| Full-request p95 | 12.56 s |
| Throughput | 8.34 requests/min |
| Sampled host CPU / memory used | 39–50% / about 4.4 GiB |
| Correct and accepted / blocks / provider timeouts | 9/10 / 1/10 / 0/10 |

The latency target was 30 seconds. At this sample size the reported full-request p95 equals the maximum. The combined criterion required all ten requests to be accepted and therefore failed. The timer was verified as armed, and the shutdown service was invoked manually after the run. EC2 reported termination after about 5 minutes 47 seconds. The demo stack was deleted, with zero tagged demo volumes, security groups, public IPv4 allocations, or demo CloudWatch log groups remaining. The operator confirmed removal of the temporary S3 objects and bucket. The separately approved IAM bootstrap was outside demo-stack cleanup. An earlier attempt exceeded its two-hour window, which motivated the instance-local termination safeguard. The scheduled timer firing itself remains untested.

## Cost model

Historical avoided hosted cost was `$0.340384 − $0.110648 = $0.229736` across 120 prompts, or **$1.914 per 1,000 requests** for that mix. The 67.49% reduction compares hosted token charges from saved successful-call receipts. Local compute, electricity, idle time, storage, networking, monitoring, taxes and labor are outside that calculation. Interrupted calls are not fully reconciled to an account bill. The hosted tier was disabled during the AWS demo.

At the Phase 5G planning rate of $0.192/compute hour and 8.34 requests/min, fully utilized sequential compute is approximately **$0.38 per 1,000 requests**. Including the planning public IPv4 rate of $0.005/hour raises this to **$0.39 per 1,000 requests**. The timed demo corresponds to about **$0.02** in compute plus IPv4 at those rates. These are historical planning assumptions and a usage estimate. Actual invoices, local electricity, storage duration and requests, transfer, monitoring retention and operator labor were not measured for this run.

An illustrative break-even model uses `N = F / (s − v)`, where `F` is fixed cost, `s = $0.00191447` is avoided hosted spend per request on the historical mix, and `v` is local variable cost. At measured throughput, `v ≈ $0.000394` including IPv4. A hypothetical $2.40 monthly fixed gp3 cost then breaks even at **about 1,580 requests/month**, assuming instance time scales with load. In an always-on illustration, 730 hours of compute and IPv4 plus $2.40 storage costs $146.21/month. Counting those hours as fixed gives **about 76,400 requests/month** before additional costs. This second scenario includes idle time and must not add the same hourly charges again as variable costs. Both examples combine measurements from different workloads for sensitivity analysis. Actual break-even depends on utilization, prompt mix, tokens, escalation rate, and the quality requirement.

## Security and reliability limits

- Offline tests exercise hosted authorization, allowlist, reservations, reconciliation, rate limits, bounded queues, retries, circuit breakers, and cancellation with fakes. Real-provider evidence covers local Qwen in native and containerized environments and on EC2. The historical Grok receipts establish research benchmark usage. Live hosted gateway behavior has limited validation.
- Request cancellation prevents further work once observed. Synchronous provider calls can continue until completion or transport timeout, and Ollama can continue computing after a client-side timeout. The worker retains its permit until it exits. ASGI disconnect detection depends on the server and transport.
- Structured application events use request IDs, safe profile identifiers, reason codes and timings. Prompts, answers, credentials and provider response bodies are excluded from application telemetry. Server and Ollama logs have independent behavior. Metrics are bounded and process-local.
- Admission, rate limits, breaker state and budgets are process-local. Restart resets the budget ledger, and multiple workers or replicas do not share accounting. A single EC2 demo establishes deployment feasibility. Formal privacy compliance, production certification and high availability have not been established.
- False rejections, consistent incorrect answers, and poor ambiguous-prompt acceptance remain open. The ten-question CPU sample supports a demonstration and provides limited tail-latency evidence. Future research should separately evaluate answerability and semantic equivalence on a new held-out set with explicit safety margins.

## Reproducibility

Run from the repository root with the local Python environment.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -q
.\.venv\Scripts\python.exe -B runs/grok-openrouter-final/verify_results.py
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\python.exe -B benchmarks/verifier_reliability/summarize.py benchmarks/verifier_reliability/trials-v1.jsonl benchmarks/verifier_reliability/review-v1.json
.\.venv\Scripts\python.exe -B benchmarks/verifier_experiment/analyze.py
```

The historical verifier checks all 19 source hashes, the dataset hash, and headline metrics. Phase 7A reran the 30-test suite and reproduced both offline analysis summaries from saved records. The Phase 6B dataset hash is `100915339dd69c7f8e0f2ce5cd834a11d1b5ca7d60110e6bbfc053d904055752`. The Phase 6C dataset hash is `37e317149cb9230fa0845ac2d826d08cc3fedfd5bb27157a0f66c509c343c655`, and the frozen candidate implementation hash is `d6e7bb4cc633f7ee7c8c3da845e6632227ca639a37011acbf2a53b7e9318567f`. All four Phase 6C freeze entries matched. Replay timing varies by machine and run. AWS and Phase 6A measurements come from the saved phase reports and execution evidence.

- [Historical evidence](../runs/grok-openrouter-final/README.md)
- [Local gateway and tests](trustroute-local.md)
- [AWS runbook](trustroute-aws-preflight.md)
- [AWS CPU harness](../deploy/aws/cpu_acceptance.py)
- [Phase 6B report and methodology](../benchmarks/verifier_reliability/REPORT.md)
- [Phase 6C report and methodology](../benchmarks/verifier_experiment/REPORT.md)

## Proposed README structure

1. Project purpose and executive results with separate labels for historical, gateway and experimental evidence.
2. Request lifecycle diagram and short description of the privacy boundary.
3. Local quickstart, authentication and offline test commands.
4. Historical reproduction and benchmark evidence index.
5. AWS CPU demonstration, cost assumptions and cleanup.
6. Reliability findings, limitations and future research.
