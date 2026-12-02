# TrustRoute first-launch handoff

Phase 5F is preparation only. Run the launch and transfer steps after separate approval.

## Operator authorization gate

AWS CLI 2.39.3 is installed, but no workstation profiles are configured.
Earlier CloudShell evidence establishes read access in that console session.
It does not identify or verify the intended non-root deployment operator.
Before launch, sign in with the approved non-root operator, confirm its
principal privately with STS, and have an administrator review the effective
policy, boundaries, and organization controls. These are required permissions
to verify, not confirmed denials:

- CloudFormation: CreateChangeSet, DescribeChangeSet, ExecuteChangeSet,
  DeleteChangeSet, DescribeStacks, DescribeStackEvents and DeleteStack
  for the demo stack and its change sets. Include ValidateTemplate and
  GetTemplateSummary where needed for review.
- Underlying template operations: scope the execution principal to creation
  and cleanup of the demo EC2 instance, root EBS volume, network interface,
  security group, tags, IAM role, inline policy, and instance profile.
  The current template deploys without a separate CloudFormation service role.
  Scope iam:PassRole to the generated demo EC2 role with
  iam:PassedToService=ec2.amazonaws.com. Review the resulting role ARN
  and generated-name scoping with the administrator before approval.
- Session Manager: ssm:StartSession on the demo instance and approved
  shell/port-forwarding documents, ssm:TerminateSession on the operator's
  sessions, and ssmmessages:OpenDataChannel for those sessions.
- Status and cleanup: ec2:DescribeInstances, DescribeVolumes,
  DescribeSnapshots, DescribeAddresses and DescribeSecurityGroups,
  ssm:DescribeInstanceInformation, logs:DescribeLogGroups, and scoped
  ec2:StopInstances and ec2:TerminateInstances. Grant delete access for
  independently created leftovers only if the cleanup plan requires it.
- Artifact publisher: s3:PutObject, GetObject and DeleteObject on the
  approved demo object prefix. Versioned buckets need scoped
  ListBucketVersions and DeleteObjectVersion for permanent cleanup.
- Billing reviewer: verify current charges and commitments in Billing,
  and check the existing budget and email subscriptions. CLI budget
  checks require budgets:ViewBudget. Do not create or change a budget
  as part of this review.

IAM simulation, if available and authorized, is advisory. A successful
read-only query or template validation does not prove write authorization.

## Pinned local artifacts

| Item | Value |
|---|---|
| Region and candidate AZ | us-east-1 / us-east-1f |
| Amazon Linux 2023 AMI | ami-0c230065b91270bc6, x86_64, /dev/xvda |
| Gateway local image | hybridslm-llm-gateway:latest, linux/amd64 |
| Gateway OCI manifest digest | sha256:7d1e791460555e71b2c89c2fb3c8f460b3db6fcb1c6f368c858416f06f7916f2 |
| Gateway image config digest | sha256:eee02a5f53876e19c16a2fb271e05d561f4f41479f53beff70630893e4f119b6 |
| Exported gateway tar SHA-256 | 5cad6af1e95d19a0a7ca54393d4f0f54daf2020d39292931b107e471ed9b8906 |
| Qwen model observed locally | qwen3.5:4b, sha256:2a654d98e6fba55d452b7043684e9b57a947e393bbffa62485a7aac05ee4eefd |
| Ollama container | `ollama/ollama@sha256:93c1376d651a9f1579ee40cc5763852f08b204466371e4bb64bca2a1d8d08e2d`, pulled on the x86_64 EC2 demo. |
| Python | 3.12.12 |
| Direct runtime packages | FastAPI 0.162.0, Uvicorn 0.54.0, HTTPX 0.28.1, Pydantic 2.13.5 |
| Observed transitive runtime packages | annotated-doc 0.0.5, annotated-types 0.8.0, anyio 4.16.0, certifi 2026.10.23, click 8.5.0, h11 0.16.0, httpcore 1.0.9, idna 3.20, opentelemetry-api 1.45.2, pydantic_core 2.46.5, starlette 1.10.0, typing_extensions 4.16.0, typing-inspection 0.4.4 |

The tar is staged in ignored experiments/trustroute-aws/. Reuse that tar.
If it is regenerated, compute a new archive checksum. The image identifier
and archive checksum serve different purposes. The classic Docker image store
on EC2 reports the config digest in `docker image inspect --format '{{.Id}}'`.
Compare it with the config digest recorded from the checksummed archive.
A future rebuild still needs a pinned base digest and hashed dependency lock.

The November 10 EC2 retry pulled a different digest for the mutable
`qwen3.5:4b` tag. The digest guard stopped the run before inference.
Stage the exact approved model before another retry. The gateway returned
readiness 200 inside its container, but Docker reported no published port
and the host loopback health check failed. Verify private host access before
running an authenticated smoke test.

## Approved launch sequence

1. Confirm billing visibility, the existing 10 USD budget and its 5/8 USD
   actual alerts, the operator permissions above, the existing routed subnet,
   and the Ollama digest. AL2023 must have a current SSM Agent, Docker Engine
   and Compose v2 before deployment. Verify the latter on the instance.
2. Use an existing private S3 bucket in us-east-1 with Block Public Access
   and encryption enabled, under a dedicated object prefix. This is the selected
   transfer method. The bucket and its policies are still unverified. If a
   suitable bucket does not exist, its creation needs separate approval.
3. Create a local bundle from the staged image tar plus deploy/aws/compose.yaml
   and deploy/aws/cpu_acceptance.py, retaining those relative paths. Save its
   SHA-256 independently, then upload the bundle only after approval:

       aws s3 cp trustroute-bundle.tar.gz "s3://$BUCKET/trustroute-demo/$RUN_ID/trustroute-bundle.tar.gz" --region us-east-1 --sse AES256
       artifact_url=$(aws s3 presign "s3://$BUCKET/trustroute-demo/$RUN_ID/trustroute-bundle.tar.gz" --region us-east-1 --expires-in 300)

   Treat the HTTPS URL as a short-lived bearer credential. Pass it privately
   through an approved channel, not chat, logs, scripts, or user data.
4. Use the existing-profile CloudFormation command in trustroute-aws-preflight.md
   with a fresh stack and the UTC shutdown deadline. Once SSM is online,
   verify the shutdown timer in the approved session before continuing. Check
   `docker version`, `docker compose version`, and `uname -m`.
   Download in the deployment directory via a silent prompt:

       read -rsp 'Temporary artifact URL: ' artifact_url; printf '\n'
       printf 'url = "%s"\n' "$artifact_url" | curl --fail --silent --show-error --proto '=https' --config - --output trustroute-bundle.tar.gz
       unset artifact_url
       read -rp 'Trusted bundle SHA-256: ' bundle_sha
       printf '%s  trustroute-bundle.tar.gz\n' "$bundle_sha" | sha256sum -c -

   Stop if verification fails. Extract only after the bundle check, compare
   the inner image tar with its recorded checksum, then docker load and inspect
   the image ID. Set TRUSTROUTE_IMAGE to hybridslm-llm-gateway:latest after
   verification, or retag explicitly to match the preflight runbook.
5. Follow the preflight runbook for Compose initialization with the verified
   model archive, health and unauthenticated 401 checks, and
   Session Manager port forwarding. Check the full model digest before the CPU
   benchmark. Abort on mismatch. Use the confidential key over the tunnel.
   Run the strictness-4 CPU harness at concurrency 1 and retain only its
   safe metrics. Check host CPU and memory, elapsed time, and gateway logs.
6. Delete the staging object after verifying transfer:
   `aws s3 rm "s3://$BUCKET/trustroute-demo/$RUN_ID/trustroute-bundle.tar.gz" --region us-east-1`.
   On a versioned bucket, review and remove only the demo versions and delete
   marker under the approved retention policy. Delete the demo stack as soon as
   the experiment finishes and verify the instance and root disk are gone. The
   timer terminates the instance at the cutoff if the operator session ends
   early. Use the runbook's inventory steps to confirm cleanup.

Two running hours cost an estimated 0.394 USD for EC2 plus one public IPv4,
or 2.79 USD including 30 GiB of gp3 retained for a full month. Reserve a
5 USD first-session planning allowance for incidentals. This is not a hard
maximum. Budget alerts, account charges, and resource-stop permissions are
unverified. Retained storage and logging can incur charges after shutdown.
