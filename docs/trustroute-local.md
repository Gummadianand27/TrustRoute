# TrustRoute local gateway

From the repository root in PowerShell with Python 3.12:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-gateway.txt
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m uvicorn trustroute.api:app --host 127.0.0.1 --port 8000
```

Reuse the existing virtual environment if present. The gateway requirements
are separate from the research lockfile. Tests use fake providers.

Before starting Uvicorn, set one or both verifier environment variables
in its process environment. Restart the server to reload them.

- `TRUSTROUTE_PUBLIC_SUPPORT_SHA256`
- `TRUSTROUTE_CONFIDENTIAL_OPERATIONS_SHA256`

Each verifier is the lowercase SHA-256 hex digest of an independently
generated, high-entropy application key (use at least 32 random bytes).
Store keys and verifier configuration outside source control. Clients send
their key via the `X-API-Key` header. Missing, invalid, or ambiguous
configuration fails closed. Offline tests supply synthetic keys.

Use `http://127.0.0.1:8000` and keep the server on loopback. Liveness
and readiness are unauthenticated. Readiness reveals whether the local
Ollama dependency lists the required Qwen model and performs a local
dependency check on each request.

`TRUSTROUTE_MAX_BODY_BYTES` defaults to 65536. It limits received bytes
before JSON parsing. The decoded query is still limited to 4096 characters.
Prompts and answers are uncached. Application policies do not detect
sensitive content within public prompts or provide DLP or encryption at rest.
Local Ollama has its own logging and process access controls.

Inference emits one JSON message through the trustroute.inference logger at
INFO. Configure that logger at INFO with a message-only formatter to collect
JSON lines. The event describes authentication, routing and policy using the
same ID as the HTTP response. Health probes are outside inference telemetry.
Metrics snapshots are available only in-process via app.state.metrics.snapshot().
Counters reset on restart and are per process. Latency buckets are disjoint,
with a final overflow bucket. A blocked escalation counts as a routing attempt,
but not a hosted provider call. Cost slots are USD totals and null means no
measurement is available. Hosted outcome counters remain zero while transport
is disabled. Server access logs and Ollama logs are configured independently.

Local provider resilience is configured through Settings passed to
create_app(resilience=ResilientProvider(Settings(...))). Defaults are 20 seconds
per Ollama attempt, a shared 60-second inference budget across all three Qwen
samples, and up to three attempts per sample. Transient errors use full-jitter
exponential backoff starting at 250 ms, capped at 2 seconds before applicable
Retry-After guidance. The breaker opens after three consecutive transient
attempt failures, cools down for 30 seconds, and admits one recovery probe.
Each gateway process holds its own breaker state.

The synchronous HTTP timeout limits HTTPX transport phases and does not provide
a hard wall-clock cancellation guarantee. Ollama may continue computing after
the client times out. The gateway checks the deadline before each attempt,
before waiting to retry, and after each successful provider return. The budget
does not interrupt a slow request upload or an in-flight synchronous operation.
Hosted inference is disabled in the default application.

WorkloadSettings passed to create_app(workload_settings=...) defaults to two
active inference requests, four waiting requests, and five seconds of queue
wait. Each authenticated profile gets an independent token bucket with a
burst of ten and refill of 60 requests per minute. A token is consumed before
body parsing, including requests later rejected by validation or admission.
HTTP 429 rate_limited indicates token exhaustion. HTTP 503 queue_saturated or
queue_wait_expired indicates overload. HTTP 504 admission_deadline indicates
that the shared request budget expired before inference could start.

Queued requests wait asynchronously. Cancellation of the gateway request task
releases its waiting position. Once admitted, a bounded
thread pool holds the permit through all samples and retries and until the
synchronous worker returns, even if its caller is cancelled. Ollama can keep
computing after a transport timeout, so the gateway limit bounds its own
workers and cannot enforce an exact count of model jobs inside Ollama.
Queue and token-bucket state are per process. Multiple workers or replicas
need shared coordination for a deployment-wide limit.


### Optional hosted escalation

The default application has no approved upstream and no spending allowance.
An operator can construct a custom app with
`create_app(hosted_settings=HostedSettings(slug, reported_name, estimate),
budgets={"public_support": limit})`. Import HostedSettings from
`trustroute.hosted`. Both dollar values should be decimal strings. Supply
OPENROUTER_API_KEY through the server environment. Use only an independently
approved provider slug and its exact reported provider name. Keep the custom
app on loopback. Offline tests inject a transport and use synthetic usage.

OpenRouter's [provider selection reference](https://openrouter.ai/docs/guides/routing/provider-selection)
documents the allowlist, ordering, fallback switch, and parameter requirements.
TrustRoute sends the same single-provider allowlist and fallback prohibition
on every attempt. It rejects a response with missing or mismatched provider
metadata. That response check cannot undo disclosure and relies on OpenRouter
to enforce the outbound restrictions. These routing controls do not establish
retention guarantees, data-processing terms, or compliance.

The [usage accounting reference](https://openrouter.ai/docs/guides/guides/usage-accounting)
documents the response cost field. Each attempt reserves the configured maximum
estimate, then replaces it with reported cost when available. Uncertain attempts
retain the full estimate against the budget. A receipt above the estimate
records the actual charge and freezes further spending for that profile.
The estimate is an operator-supplied assumption, not an upstream charge cap.
Use a conservative estimate and separate provider-side spending controls.
Hosted calls have a separate breaker and share the Qwen request deadline.
Budget state is per process, resets on restart, and does not coordinate
across workers or reconcile against an invoice.

After parsing the inference body, the gateway watches for ASGI http.disconnect
and also signals the worker when the request task is cancelled. Observed
cancellation stops further attempts and wakes retry backoff. A queued task
releases its slot. An admitted worker retains its permit until it returns.
The internal HTTP 499 response uses request_cancelled if a response can
still be sent. Disconnect detection depends on the ASGI server reporting
it. A synchronous call already underway can finish or time out, and Ollama
may continue computing after a transport timeout. The gateway cannot
recall a provider request once it has been submitted.
