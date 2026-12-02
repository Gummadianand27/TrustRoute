#!/usr/bin/env bash
set -euo pipefail
export AWS_PAGER=""
region=us-east-1
aws ec2 describe-instances --region "$region" --filters Name=tag:Project,Values=TrustRouteDemo --query 'Reservations[].Instances[].[InstanceId,State.Name]'
aws ec2 describe-volumes --region "$region" --filters Name=tag:Project,Values=TrustRouteDemo --query 'Volumes[].[VolumeId,State]'
aws ec2 describe-snapshots --region "$region" --owner-ids self --filters Name=tag:Project,Values=TrustRouteDemo --query 'Snapshots[].[SnapshotId,State]'
aws ec2 describe-addresses --region "$region" --filters Name=tag:Project,Values=TrustRouteDemo --query 'Addresses[].AllocationId'
aws ec2 describe-security-groups --region "$region" --filters Name=tag:Project,Values=TrustRouteDemo --query 'SecurityGroups[].GroupId'
aws logs describe-log-groups --region "$region" --log-group-name-prefix /trustroute/demo --query 'logGroups[].logGroupName'
