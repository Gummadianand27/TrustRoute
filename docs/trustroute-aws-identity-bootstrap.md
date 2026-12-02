# TrustRoute narrower deployment option

These are local drafts. They do not authorize AWS changes. The previously
validated template remains available for comparison.

1. After separate approval, an administrator reviews and validates
   ssm-bootstrap.json, then deploys that small IAM-only stack with
   CAPABILITY_IAM. Record the InstanceProfileName and InstanceRoleArn
   stack outputs privately. Its role can be assumed by EC2 and only
   grants the existing demo SSM agent actions.
2. Review and validate template-existing-profile.json. It references
   the instance profile by name and creates no IAM resources.
3. Draft the deployment permission set against the actual bootstrap role ARN.
   Allow iam:PassRole only on that ARN with iam:PassedToService set to
   ec2.amazonaws.com. Verify scoped CloudFormation, EC2, Session Manager,
   inventory and cleanup permissions before assigning the set. Keep
   TrustRouteReadOnly for inspection.
4. After launch approval, deploy the EC2 template with the existing region,
   subnet, AMI, and root-device values plus InstanceProfileName. Follow the
   preflight runbook for the required ShutdownAtUtc parameter and verify the
   timer before starting workloads. For final
   cleanup, delete the EC2 stack and wait for stack-delete-complete before
   deleting the bootstrap stack. Verify both deletions in CloudFormation.
   The temporary bucket and budget decisions remain separate.

The split keeps role creation and policy editing with the administrator.
It does not by itself prove the deployment operator has sufficient scoped
permissions. Both drafts still need AWS-side validation.
