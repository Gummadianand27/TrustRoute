# TrustRoute

[![Offline CI](https://github.com/Gummadianand27/TrustRoute/actions/workflows/ci.yml/badge.svg)](https://github.com/Gummadianand27/TrustRoute/actions/workflows/ci.yml)

TrustRoute is a local-first AI inference gateway. It runs Qwen through Ollama, verifies the local answer, and checks application privacy policy before hosted escalation.

| Evaluation | Result |
|---|---|
| Historical Qwen + Grok | **112/120 correct (93.33%)** and **67.49% lower modeled hosted API spend** than all-Grok |
| AWS CPU demo | **12.56 s full-request p95**, **8.34 requests/min** at concurrency 1, **9/10 correct and accepted locally**, one confidential policy block |
| Local verifier reliability | **165/180 correct primaries**, **118/180 correct deliveries**, **119/180 locally accepted** |
| Held-out experiment | Candidate C delivered **67/100 correct** versus **62/100** for the historical verifier. Safety non-inferiority was not established. Candidate C remains experimental. |

The evaluations used separate datasets, environments, and methods. The historical savings cover modeled hosted API spend only. [Technical report](docs/trustroute-technical-report.md)

[Quick start](#local-docker-quick-start) · [Reproduce the evidence](#reproduce-the-evidence) · [Technical report](docs/trustroute-technical-report.md) · [Repository map](#repository-map)

**Hosted inference is disabled by default.** Local verification decides whether an answer is accepted; a rejection requests escalation, but the application privacy policy independently decides whether hosted dispatch is authorized. Confidential operations remain local-only.

## Request lifecycle

```mermaid
flowchart TD
    Client --> Auth["Authenticate API key and select profile"]
    Auth --> Admission["Validate, rate limit and admit"]
    Admission --> Local["Authorize local inference and call Qwen"]
    Local --> Verify["Verify primary and two additional samples"]
    Verify -->|Accept| Answer["Return primary answer"]
    Verify -->|Request escalation| Policy["Authorize hosted destination"]
    Policy -->|Allow| Budget["Reserve budget per attempt"]
    Budget --> Hosted["Dispatch to hosted provider and reconcile"]
    Hosted --> AnswerOrError["Return answer or sanitized error"]
    Auth -->|Deny| Error["Return sanitized error"]
    Admission -->|Overload or deadline| Error
    Local -->|Provider failure| Error
    Policy -->|Deny| Error
    Answer --> Telemetry["Record structured outcome and bounded metrics"]
    AnswerOrError --> Telemetry
    Error --> Telemetry
```

At strictness 4, the historical verifier checks emptiness, answer format, hedging, and normalized-string disagreement. The primary runs at temperature 0 and the two additional samples at 0.7. Accepted requests return the primary. The [technical report](docs/trustroute-technical-report.md#architecture) includes the request sequence diagram.

- **Privacy.** The API key maps to an application profile. Confidential operations allow local inference and deny hosted dispatch. The default gateway disables hosted inference.
- **Admission.** Defaults are two concurrent requests, four waiting slots, five seconds of queue wait, and 60 requests/min per profile with burst 10.
- **Resilience.** A 60-second request deadline, 20-second provider attempt limit, bounded transient retries, and a circuit breaker govern provider work. Observed cancellation prevents further attempts. An in-flight synchronous call can continue while the worker holds capacity.
- **Hosted controls.** Eligible calls require an approved destination and a process-local budget reservation per attempt. Unknown receipts retain budget exposure. Hosted gateway controls were exercised with fake providers.
- **Telemetry.** Application events record safe identifiers, outcomes, reason codes and timings. Prompt text, answers, credentials and provider bodies are excluded. Ollama manages its own logs.

## Local Docker quick start

Use Docker Desktop in Linux container mode with Compose v2, host Ollama, and Python 3.12 for local scripts. The image uses Python 3.12.12. Install or start Qwen3.5:4B with `ollama pull qwen3.5:4b` for local development if needed. The registry tag can change. Use the [approved model digest and image pins](docs/trustroute-aws-first-launch.md#pinned-local-artifacts) for benchmark parity.

Generate a random local key and set `TRUSTROUTE_CONFIDENTIAL_OPERATIONS_SHA256` to its lowercase SHA-256 digest. The [PowerShell smoke test](docs/trustroute-docker.md#verify-in-powershell) shows how to keep the raw key in the client session and send an authenticated request.

```powershell
docker compose up -d --build --wait
Invoke-RestMethod 'http://127.0.0.1:8000/health/ready'
```

The gateway binds to `127.0.0.1:8000` and Compose connects to Ollama via `host.docker.internal:11434`. Native runs can set `TRUSTROUTE_OLLAMA_URL`. Run `docker compose down` when finished. Local tests require no hosted account. [Docker setup](docs/trustroute-docker.md) · [Native setup](docs/trustroute-local.md)

## AWS CPU demonstration

One m6i.xlarge in us-east-1f ran the gateway and pinned Ollama with encrypted root storage, IMDSv2, no inbound security-group rules, and private Session Manager access. An unauthenticated request returned 401 and the confidential smoke test passed. The ten-question CPU benchmark met its 30-second p95 target. One policy block caused the combined acceptance criterion to fail. EC2 was terminated, the demo stack deleted, and the temporary S3 artifacts removed.

An AWS run requires an approved operator, existing subnet and instance profile, verified archives, and an armed shutdown deadline. Provisioning incurs charges. [AWS runbook](docs/trustroute-aws-preflight.md) · [AWS evidence and artifact digests](docs/trustroute-technical-report.md#aws-cpu-demonstration)

## Reproduce the evidence

From the repository root in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-gateway.txt python-dotenv==1.2.2
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -q
.\.venv\Scripts\python.exe -B runs/grok-openrouter-final/verify_results.py
```

GitHub Actions runs the offline suite on Ubuntu with Python 3.12, verifies the historical benchmark and Phase 6C frozen hashes, and checks commit whitespace. It installs only FastAPI, HTTPX, and python-dotenv plus their dependencies; it does not download models or call LLM providers.

The tests use fake providers. The historical check recomputes metrics from saved responses and verifies source and dataset hashes. [Historical research](runs/grok-openrouter-final/README.md) · [Reliability evaluation](benchmarks/verifier_reliability/REPORT.md) · [Paired verifier experiment](benchmarks/verifier_experiment/REPORT.md) · [Replay commands](docs/trustroute-technical-report.md#reproducibility)

## Reliability and limitations

The verifier rejected **47/165 correct primaries** and accepted **1/15 incorrect primaries** in the 180-trial study. Only **1/36 ambiguous requests** was accepted. String disagreement can reject equivalent answers, and consistent errors can pass. Candidate C recovered justified abstentions but accepted an unjustified abstention in an authored challenge. Future research should test answerability and semantic agreement on a new held-out set.

The AWS demo provides limited tail-latency evidence from ten CPU requests. Hosted controls have limited live validation. Rate limits, breaker state and budget accounting are process-local.

## Repository map

| Path | Contents |
|---|---|
| [trustroute/](trustroute/) and [tests/](tests/) | Gateway and offline tests |
| [deploy/aws/](deploy/aws/) | CloudFormation, Compose, model staging and CPU harness |
| [benchmarks/](benchmarks/) | Local benchmark and verifier experiments |
| [runs/grok-openrouter-final/](runs/grok-openrouter-final/) | Historical Qwen/Grok benchmark |
| [src/](src/), [data/](data/), [output/](output/) | Earlier Groq research |
| [docs/](docs/) | Runbooks, technical report and release notes |

[Portfolio summary and interview notes](docs/trustroute-portfolio.md)

The initial routing research follows DataScienceBrain's *Build a Hybrid SLM+LLM Router That Proves Its Own Savings in 90 Minutes*. GSM8K attribution and terms are in [data/LICENSE-gsm8k](data/LICENSE-gsm8k).
