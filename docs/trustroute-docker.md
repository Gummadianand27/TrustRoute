# TrustRoute on Windows Docker Desktop

Use Docker Desktop in Linux container mode. Leave the existing Windows
Ollama service and qwen3.5:4b running. Stop any standalone Uvicorn process
using port 8000 before starting Compose.

Docker publishes the gateway only on 127.0.0.1:8000. Inside the container,
one Uvicorn worker listens on port 8000 so Docker can forward traffic.
The gateway runs as UID/GID 10001, with a read-only root filesystem,
no added writable mounts, no Linux capabilities, and no privilege
escalation. The limits are one CPU, 256 MiB memory and 64 processes.
The liveness health check does not depend on Ollama. Check readiness separately.

The image pins the Python patch and Debian variant by tag. Tags can be
rebuilt, dependency transitives are resolved at build time, and builds are
not byte-for-byte reproducible. Pin an image digest and a platform-specific
hashed lock for stronger reproducibility. The build context includes only the
gateway modules, gateway requirements and three historical routing sources.

## Configuration

- TRUSTROUTE_CONFIDENTIAL_OPERATIONS_SHA256 is passed through by Compose.
  Set it to the lowercase SHA-256 digest of a random local application key.
  The raw key stays in the client PowerShell process.
- TRUSTROUTE_PUBLIC_SUPPORT_SHA256 exists in the source. Compose passes only
  the confidential verifier. The default app has no hosted destination or budget.
- TRUSTROUTE_OLLAMA_URL defaults to http://127.0.0.1:11434 outside Docker.
  Compose sets http://host.docker.internal:11434.
- TRUSTROUTE_MAX_BODY_BYTES defaults to 65536 in the app.
- The model is fixed to qwen3.5:4b in providers.py. There is no model env var.
- The 60-second deadline and 20-second provider timeout are Settings fields.
  Concurrency (2), queue (4 slots, 5 seconds), and rate limit (60/minute,
  burst 10) are WorkloadSettings fields. These are Python factory settings,
  not environment variables in the current implementation.
- Access logging is disabled by the container command. For application JSON
  events configure the Python trustroute.inference logger at INFO with a
  message-only handler. There is no gateway logging environment variable.
  Ollama manages its own logs.

## Verify in PowerShell

Run from the repository root. This creates a temporary test identity and
checks only the local confidential path. The finally block removes the
development container and Compose network.

```powershell
$localAppKey = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$sha = [System.Security.Cryptography.SHA256]::Create()
$digest = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($localAppKey))
$sha.Dispose()
$env:TRUSTROUTE_CONFIDENTIAL_OPERATIONS_SHA256 = [BitConverter]::ToString($digest).Replace('-', '').ToLowerInvariant()

try {
    docker compose build
    if ($LASTEXITCODE -ne 0) { throw 'Docker build failed.' }
    docker compose up -d --wait --wait-timeout 45
    if ($LASTEXITCODE -ne 0) { throw 'Gateway startup failed.' }
    docker compose ps
    Invoke-RestMethod 'http://127.0.0.1:8000/health/live' -ErrorAction Stop
    Invoke-RestMethod 'http://127.0.0.1:8000/health/ready' -ErrorAction Stop
    $result = Invoke-RestMethod 'http://127.0.0.1:8000/v1/infer' -Method Post `
        -Headers @{'X-API-Key' = $localAppKey} -ContentType 'application/json' `
        -Body '{"query":"What is 6 times 7?","numeric":true,"strictness":4}' `
        -TimeoutSec 70 -ErrorAction Stop
    $result
    if ($result.answer -ne '42' -or $result.tier -ne 'slm' -or $result.escalated) {
        throw 'Unexpected smoke-test result.'
    }
} finally {
    $logLines = docker compose logs --no-color gateway
    if (($logLines -join "`n").Contains($localAppKey) -or
        ($logLines -join "`n").Contains('What is 6 times 7?')) {
        Write-Warning 'A smoke-test sentinel appeared in container logs.'
    }
    docker compose down
    Remove-Item Env:\TRUSTROUTE_CONFIDENTIAL_OPERATIONS_SHA256 -ErrorAction SilentlyContinue
    Remove-Variable localAppKey -ErrorAction SilentlyContinue
}
```

A policy-blocked 403 indicates the verifier requested escalation and the
confidential boundary held. Inspect the safe response without lowering strictness.

## If the gateway is live but Ollama readiness fails

Check the Windows listener with
`Get-NetTCPConnection -State Listen -LocalPort 11434 | Select-Object LocalAddress`.
Docker Desktop resolves host.docker.internal to a host address. A loopback-only
Ollama listener may be unreachable from a container. Test readiness before
changing any host settings. [Docker Desktop networking](https://docs.docker.com/desktop/features/networking/networking-how-tos/)

If a binding change is required and approved, identify a specific Windows
interface address reachable from Docker Desktop, set the Windows user
environment variable OLLAMA_HOST to that address followed by :11434, then
fully quit and restart Ollama. If needed, change TRUSTROUTE_OLLAMA_URL in
Compose to that same approved address. Restrict TCP 11434 in Windows Firewall
to the Docker traffic that requires it. Binding to an interface makes Ollama
reachable beyond loopback. Avoid a wildcard bind, LAN-wide rules and router
port forwarding. Restore the loopback binding after testing.
[Ollama configuration FAQ](https://docs.ollama.com/faq)
