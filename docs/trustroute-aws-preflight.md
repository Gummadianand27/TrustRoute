# TrustRoute AWS preflight and operator runbook

**Planning only. Run provisioning and deployment commands only after approval.**
Use us-east-1 and an approved existing VPC/subnet with DNS, an IPv4 internet
gateway route, and network ACLs permitting outbound HTTPS and return traffic.
This template assigns an ephemeral public IPv4 for outbound access and creates
a security group with zero ingress. An IPv4 assignment is addressing, the
internet gateway supplies a route, and the security group controls access.
The template adds no VPC, NAT, load balancer, database, or GPU.

## Read-only account preflight

Use AWS CLI v2 and the Session Manager plugin with an approved identity. These
examples use Bash from a workstation with the repository. Substitute the subnet,
VPC and vetted AMI IDs without sharing account identifiers in reports.

```bash
export AWS_REGION=us-east-1 AWS_PAGER=""
aws sts get-caller-identity --query 'length(Account)' --output text
aws ec2 describe-subnets --subnet-ids "$SUBNET" --query 'Subnets[0].{Vpc:VpcId,AZ:AvailabilityZone,FreeIPs:AvailableIpAddressCount}'
aws ec2 describe-route-tables --filters "Name=vpc-id,Values=$VPC" --query 'RouteTables[].{Associations:Associations,Routes:Routes}'
aws ec2 describe-vpc-attribute --vpc-id "$VPC" --attribute enableDnsSupport
aws ec2 describe-network-acls --filters "Name=association.subnet-id,Values=$SUBNET"
AZ=$(aws ec2 describe-subnets --subnet-ids "$SUBNET" --query 'Subnets[0].AvailabilityZone' --output text)
aws ec2 describe-instance-type-offerings --location-type availability-zone --filters "Name=location,Values=$AZ" Name=instance-type,Values=m6i.xlarge
aws service-quotas get-service-quota --service-code ec2 --quota-code L-1216C47A --query 'Quota.Value'
aws ec2 describe-instances --filters Name=instance-state-name,Values=pending,running --query 'Reservations[].Instances[].InstanceType'
aws ec2 describe-images --image-ids "$AMI" --query 'Images[0].{Arch:Architecture,Root:RootDeviceName,Devices:BlockDeviceMappings,State:State,Owner:OwnerId}'
aws cloudformation validate-template --region us-east-1 --template-body file://deploy/aws/template-existing-profile.json --query 'Capabilities'
bash deploy/aws/inventory.sh
```

Confirm four free Standard On-Demand vCPUs after existing use, at least one
subnet address, and an offered m6i.xlarge. An offering does not guarantee launch
capacity. Verify the AMI owner, Linux x86_64 architecture, root device and root
snapshot size (at most 30 GiB). Require a current running SSM Agent, Docker
Engine and Compose v2 on the vetted AMI, or install the reviewed versions after
approval. Verify organizational policies allow EC2, role creation/pass-role,
and port-forwarding sessions. The instance role grants only named SSM agent
operations. Its wildcard resource applies to the agent operations rather than
granting wildcard actions. Scope operator permissions separately to the demo
instance and approved session documents. [SSM prerequisites](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-prerequisites.html)

## Deployment after approval

Pin and record the AMI ID, root device, approved Ollama image digest and version,
and gateway image ID. Build the gateway image as linux/amd64 from the repository
root. Record Docker Engine and Compose versions and capture the image's package
versions. The Dockerfile pins Python 3.12.12 and requirements-gateway.txt pins
direct dependencies. The base tag and transitive resolutions still need a
digest and hashed lock for reproducible rebuilds. The model tag is mutable.
Record the full model digest from Ollama /api/tags and compare it against an
approved digest before benchmark execution.

```bash
docker build --platform linux/amd64 -t trustroute:demo .
docker image inspect trustroute:demo --format '{{.Id}}'
docker run --rm --network none trustroute:demo python -m pip list --format=freeze
docker save -o trustroute-image.tar trustroute:demo
tar -czf trustroute-bundle.tar.gz trustroute-image.tar deploy/aws/compose.yaml deploy/aws/cpu_acceptance.py
sha256sum trustroute-bundle.tar.gz > trustroute-bundle.sha256
```

Select an approved existing HTTPS artifact transfer path and verify the bundle
SHA-256 on EC2 before extraction. The stack creates no transfer resource or
registry. Do not log presigned URLs. If no approved transfer path exists,
resolve that prerequisite before launch.

Use the revised existing-profile template for the next approved run. Verify
that no `trustroute-demo` stack exists, and set `INSTANCE_PROFILE` to the
approved bootstrap stack's instance profile output. Start with a fresh stack
because the timer is installed on first boot and the creation signal is checked
only when CloudFormation creates the instance. Keep rollback enabled.

From Bash at the repository root, generate the deadline immediately before
deploying. The 115-minute window starts before instance creation and leaves five
minutes for poweroff and termination within the planned two-hour session.

```bash
SHUTDOWN_AT_UTC=$(date -u -d '+115 minutes' '+%Y-%m-%d %H:%M:%S UTC')
printf 'Approved run shutdown deadline: %s\n' "$SHUTDOWN_AT_UTC"
aws cloudformation create-stack --region us-east-1 --stack-name trustroute-demo \
  --template-body file://deploy/aws/template-existing-profile.json --on-failure ROLLBACK \
  --parameters "ParameterKey=Vpc,ParameterValue=$VPC" \
  "ParameterKey=Subnet,ParameterValue=$SUBNET" "ParameterKey=Ami,ParameterValue=$AMI" \
  "ParameterKey=RootDevice,ParameterValue=$ROOT_DEVICE" \
  "ParameterKey=InstanceProfileName,ParameterValue=$INSTANCE_PROFILE" \
  "ParameterKey=ShutdownAtUtc,ParameterValue=$SHUTDOWN_AT_UTC"
aws cloudformation wait stack-create-complete --region us-east-1 --stack-name trustroute-demo
```

Continue only after successful stack creation. The instance must arm a
persistent systemd timer, confirm its next trigger matches the approved UTC
deadline, and signal CloudFormation. Without the signal, creation fails after
the 10-minute resource signal timeout and CloudFormation attempts rollback.
If creation or rollback fails, inspect stack events and inventory, then
terminate any surviving demo instance and delete the stack.

```bash
INSTANCE=$(aws cloudformation describe-stacks --stack-name trustroute-demo --query "Stacks[0].Outputs[?OutputKey=='InstanceId'].OutputValue | [0]" --output text)
aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$INSTANCE" --query 'InstanceInformationList[].PingStatus'
aws ssm start-session --target "$INSTANCE"
```

Before downloading artifacts or starting Docker, verify from the SSM shell:

```bash
sudo systemctl is-enabled trustroute-shutdown.timer
sudo systemctl is-active trustroute-shutdown.timer
sudo systemctl list-timers --all trustroute-shutdown.timer
sudo systemctl cat trustroute-shutdown.service
```

Require `enabled`, `active`, the expected future trigger, and a service that
calls `systemctl --no-block poweroff`. If any check fails, delete the demo
stack immediately. Finish and save safe results before the cutoff. Poweroff
terminates the instance and deletes its root disk. The timer survives session
loss and ordinary reboots. A guest OS hang or AWS rollback failure can still
require manual termination.

On EC2, after receiving and verifying the bundle, run the following in the
directory where it was downloaded. Confirm the checksum matches a trusted copy
before continuing. Use an approved root-controlled deployment directory and
shell with Docker permission. Never paste an application API key into the EC2
shell. Generate a random key on the operator workstation and transfer only the
digest via the silent prompt. The server receives the digest through its
runtime environment. User data contains only the shutdown timer setup.

Export the approved model from the local Ollama store before launch. From the
repository root in PowerShell, run the following. Keep the printed SHA-256 with
the archive transfer instructions.

```powershell
.\.venv\Scripts\python.exe -B deploy/aws/stage_model.py "$env:TEMP/trustroute-qwen3.5-4b-2a654d98e6fb.tar"
```

After the approved transfer, verify the model archive against the recorded
SHA-256 on EC2 before extracting it.

```bash
sha256sum -c trustroute-bundle.sha256
tar -xzf trustroute-bundle.tar.gz
docker load -i trustroute-image.tar
export TRUSTROUTE_IMAGE=trustroute:demo
docker image inspect "$TRUSTROUTE_IMAGE" --format '{{.Id}}'
export OLLAMA_IMAGE='ollama/ollama@sha256:REPLACE_WITH_APPROVED_DIGEST'
read -rsp 'Confidential key digest: ' TRUSTROUTE_CONFIDENTIAL_OPERATIONS_SHA256
printf '\n'
export TRUSTROUTE_CONFIDENTIAL_OPERATIONS_SHA256
mkdir -p approved-model
read -rp 'Trusted model archive SHA-256: ' model_sha
printf '%s  trustroute-qwen3.5-4b-2a654d98e6fb.tar\n' "$model_sha" | sha256sum -c - || exit 1
tar -xf trustroute-qwen3.5-4b-2a654d98e6fb.tar -C approved-model
export TRUSTROUTE_MODEL_DIR="$(pwd)/approved-model"
docker compose -p trustroute -f deploy/aws/compose.yaml up -d ollama
docker compose -p trustroute -f deploy/aws/compose.yaml exec -T ollama ollama --version
docker compose -p trustroute -f deploy/aws/compose.yaml exec -T ollama ollama list
docker compose -p trustroute -f deploy/aws/compose.yaml up -d --pull never --no-recreate gateway
curl --fail http://127.0.0.1:8000/health/live
curl --fail http://127.0.0.1:8000/health/ready
docker compose -p trustroute -f deploy/aws/compose.yaml exec -T gateway python -c 'import json,urllib.request; print(next(m["digest"] for m in json.load(urllib.request.urlopen("http://ollama:11434/api/tags",timeout=5))["models"] if m["name"]=="qwen3.5:4b"))'
curl -s -o /dev/null -w '%{http_code}\n' -H 'Content-Type: application/json' -d '{"query":"synthetic"}' http://127.0.0.1:8000/v1/infer
```

Ollama mounts a writable copy extracted from the verified model archive on
encrypted root EBS. Its model-list endpoint returned HTTP 500 with a read-only
mount during local validation. Ollama has no published ports and joins only
the internal inference network. The
gateway also joins a standard bridge so Docker can publish the port on host
loopback. That bridge permits outbound networking from the gateway. Hosted
inference is disabled in the gateway configuration, and the EC2 security group
has no inbound rules. Both services use manual restart
behavior. Verify the runtime port mappings and 401 for unauthenticated
inference before using the application key through the tunnel:

```bash
aws ssm start-session --target "$INSTANCE" --document-name AWS-StartPortForwardingSession --parameters '{"portNumber":["8000"],"localPortNumber":["8000"]}'
```

Keep logs local for the first session. Review only safe TrustRoute event
fields. If CloudWatch collection is approved later, scope write permissions to
one demo log group and set seven-day retention. Keep HTTP request bodies,
headers, generated answers and raw Ollama logs out of the export.

## CPU acceptance run

On an otherwise idle instance, before any inference, run the harness once:

```bash
docker compose -p trustroute -f deploy/aws/compose.yaml exec -T gateway python -B - < deploy/aws/cpu_acceptance.py
```

The harness uses the packaged FastAPI app in process with a temporary
confidential identity, default resilience settings, and concurrency 1.
It checks no model is resident, then runs ten labeled prompts at strictness 4.
The first request is cold and subsequent requests form the warm cohort.
It records Ollama's reported load duration and provider-attempt wall times,
whole-request latency, host-wide CPU interval utilization and post-request
memory. CPU and memory readings are host-level observations, not per-process
peaks. Nearest-rank p95 is the maximum at this sample size. The provisional
target requires every request to succeed and full-request p95 at most 30 s.
Labeled exact-answer accuracy is separate from verifier acceptance. Compute
cost per 1,000 submitted requests uses measured serial throughput and the
assumed 0.192 USD/hour rate. A deadline failure remains in the distribution.

## Cost cap, shutdown, and rollback

Plan 0.384 USD compute plus 0.010 USD IPv4 for two running hours. The 30 GiB
gp3 volume is about 2.40 USD if retained all month, giving a modeled subtotal
of 2.79 USD. Allow up to 5 USD as a first-session planning envelope for incidental
storage/transfer/monitoring, not a guaranteed AWS charge ceiling. Confirm
account pricing and rates before approval. Set a 10 USD monthly AWS Budget
with actual alerts at 5 and 8 USD and forecast at 10 USD. Confirm notifications
and set a separate operator reminder before the instance cutoff. Budget
notifications do not shut down EC2.
[EC2 pricing](https://aws.amazon.com/ec2/pricing/on-demand/)
[EBS pricing](https://aws.amazon.com/ebs/pricing/)
[VPC pricing](https://aws.amazon.com/vpc/pricing/)
[AWS Budgets](https://aws.amazon.com/aws-cost-management/aws-budgets/)

On EC2, stop the Compose stack with
`docker compose -p trustroute -f deploy/aws/compose.yaml down`.
For a software rollback, load the previously approved archive, select its
recorded image tag/ID and prior Compose configuration, and repeat the deployment
and health checks. Keep the model volume only if the approved retention plan
requires it. Then end the SSM sessions and run from the operator workstation:

```bash
aws cloudformation delete-stack --stack-name trustroute-demo
aws cloudformation wait stack-delete-complete --stack-name trustroute-demo
bash deploy/aws/inventory.sh
```

If stack deletion fails and the demo instance is still running, use
`aws ec2 terminate-instances --instance-ids "$INSTANCE"`, wait for
`instance-terminated`, then resolve the stack deletion failure. The instance
timer handles EC2 and its root disk. Finish stack and artifact cleanup separately.
Snapshots, retained log groups, artifact storage, and separately allocated
addresses can still incur charges. The inventory is tag/prefix scoped.
Also review untagged resources, artifact storage and billing for the demo time
window. Remove approved leftovers individually and verify billing after usage
records post.
