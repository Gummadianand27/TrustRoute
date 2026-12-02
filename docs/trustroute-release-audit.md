# Phase 7B release audit

The working tree contains two tracked edits and the proposed additions below.
The tracked tree before the release contained 76 files totaling 1,251,813 bytes.
Git reported about 765 KiB of loose objects and 465 KiB of packed objects.
The benchmark, deployment, gateway and test additions total about 404 KB.

## Proposed commit contents

- `README.md`, `.gitignore`, and this audit.
- `.dockerignore`, `Dockerfile`, `compose.yaml`, and `requirements-gateway.txt`.
- The Python source files in `trustroute/` and `tests/`.
- The seven deployment source files in `deploy/aws/`.
- `benchmarks/local_gateway.py` and the evaluation scripts, frozen datasets,
  reviewed synthetic captures, results, hashes, and reports under
  `benchmarks/verifier_reliability/` and `benchmarks/verifier_experiment/`.
- `docs/trustroute-aws-first-launch.md`, `docs/trustroute-aws-identity-bootstrap.md`,
  `docs/trustroute-aws-preflight.md`, `docs/trustroute-docker.md`,
  `docs/trustroute-local.md`, `docs/trustroute-technical-report.md`, and
  `docs/trustroute-portfolio.md`.

Historical research lives under `src/`, `data/`, `output/`, and
`runs/grok-openrouter-final/`. It retains its original sources and evidence.
The release contains separate research and production code paths and preserves
the attributed public benchmark prompts and synthetic evaluation captures.

## Hygiene

A pattern scan of the proposed text and reachable Git history found no matching
AWS access keys, private keys, common GitHub or OpenRouter token patterns, or
S3 signatures. The scan does not establish the absence of every secret format.
Account-specific deployment outputs and policy drafts are in the ignored
`experiments/` directory. Keep them local with the image archives, model
weights, real dotenv files, caches, provider logs, and temporary tooling.
The ignore rules cover common archive, weight, key and log extensions. The
public release retains the published AMI identifier and reproducibility digests.

## Verification and release gate

- All 30 offline tests passed. The test environment emitted a Starlette
  TestClient deprecation warning.
- The historical verification command matched 19 source hashes, the historical
  dataset hash and the published benchmark metrics.
- All four Phase 6C freeze entries matched. The README metrics were reconciled
  with the technical and experimental reports.
- Mermaid 11 parsed all three diagrams in the README and technical report.
  Relative links and heading anchors in the README, report and portfolio notes
  resolved. Git whitespace checks passed.

Review the proposed file list before staging or publication. No commit or push
was made in this phase. GitHub rendering can be checked in the release preview.
