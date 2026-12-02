# TrustRoute portfolio notes

**Project description.** TrustRoute is a local-first AI gateway that verifies Qwen answers, enforces application-specific privacy boundaries, and controls eligible hosted escalation through authorization and budget reservations.

**GitHub description.** Local-first FastAPI inference gateway with Qwen verification, privacy-aware escalation, offline benchmarks, and a private AWS CPU demo.

## Résumé bullets

- Built a FastAPI inference gateway around an existing Qwen/Grok router, adding profile-based privacy enforcement, bounded admission, provider resilience, and per-attempt budget reservations. Verified gateway behavior with 30 offline tests.
- Deployed and cleaned up a private AWS EC2 CPU demo with Docker and Systems Manager. Measured 12.56 s full-request p95 at concurrency 1 on ten prompts, with nine correct local deliveries and one confidential policy block.
- Evaluated verifier reliability across 180 local trials and 100 held-out paired triplets. Documented false rejections and consistent errors, and kept an experimental abstention-aware candidate out of production pending stronger safety evidence.

## Interview explanation

I wanted a gateway that could use a local model without treating every model answer as reliable or every application as eligible for hosted inference. TrustRoute samples Qwen three times at strictness 4, applies the historical verifier, and checks privacy policy before reserving budget for any eligible hosted attempt. The original research reported 93.33% hybrid accuracy and 67.49% lower modeled hosted API spend on its 120-question workload. The AWS demo validated private local inference on CPU. The offline studies showed that agreement can accept consistent errors and reject semantically equivalent answers. Those results inform the next research experiment while the deployed verifier retains historical behavior.
