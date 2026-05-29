#!/usr/bin/env bash
# Deploy Harrier MCP to ECS Fargate.
#
# First run: provisions all infrastructure via Terraform, then builds and
# deploys the Docker image.  Subsequent runs only build, push, and update
# the ECS service (Terraform is idempotent and skips unchanged resources).
#
# Required env / AWS profile:
#   AWS credentials must be available (default profile or AWS_PROFILE).
#
# Optional overrides:
#   IMAGE_TAG      Git SHA used as image tag (default: current HEAD short SHA)
#   AWS_REGION     (default: ap-southeast-2)
#   SKIP_TESTS     Set to 1 to skip pytest
set -euo pipefail

repo_root="$(cd "$(dirname "$0")/.." && pwd)"
tf_dir="$repo_root/infra/terraform"
mcp_dir="$repo_root/mcp-server"

region="${AWS_REGION:-ap-southeast-2}"
account_id="$(aws sts get-caller-identity --query Account --output text)"
ecr_repo="harrier-emr-mcp"
ecs_cluster="devops-agent-demo-demo-s4-cluster"
ecs_service="harrier-emr-mcp"
task_family="harrier-emr-mcp"
image_tag="${IMAGE_TAG:-$(git -C "$repo_root" rev-parse --short HEAD 2>/dev/null || echo "local-$(date +%s)")}"

ecr_uri="${account_id}.dkr.ecr.${region}.amazonaws.com/${ecr_repo}"
image_full="${ecr_uri}:${image_tag}"

echo "╔══════════════════════════════════════╗"
echo "║   Harrier MCP — ECS deploy           ║"
echo "╠══════════════════════════════════════╣"
echo "  Account : $account_id"
echo "  Region  : $region"
echo "  Image   : $image_full"
echo "╚══════════════════════════════════════╝"
echo ""

# ── 1. Tests ─────────────────────────────────────────────────────────────────
if [[ "${SKIP_TESTS:-0}" != "1" ]]; then
  echo "── Running tests ──"
  cd "$mcp_dir"
  python3 -m pytest -q
  cd "$repo_root"
  echo ""
fi

# ── 2. Terraform: ECR first (so we can push the image before ECS is created) ─
echo "── Terraform: provisioning ECR repository ──"
cd "$tf_dir"
terraform init -input=false -upgrade
terraform apply -auto-approve -input=false \
  -target=aws_ecr_repository.harrier \
  -target=aws_ecr_lifecycle_policy.harrier \
  -var="image_tag=${image_tag}"
cd "$repo_root"
echo ""

# ── 3. ECR login ─────────────────────────────────────────────────────────────
echo "── Logging in to ECR ──"
aws ecr get-login-password --region "$region" \
  | docker login --username AWS --password-stdin \
    "${account_id}.dkr.ecr.${region}.amazonaws.com"
echo ""

# ── 4. Build Docker image ─────────────────────────────────────────────────────
echo "── Building Docker image (linux/amd64) ──"
docker build \
  --platform linux/amd64 \
  --tag "${image_full}" \
  --tag "${ecr_uri}:latest" \
  "$mcp_dir/"
echo ""

# ── 5. Push to ECR ───────────────────────────────────────────────────────────
echo "── Pushing to ECR ──"
docker push "${image_full}"
docker push "${ecr_uri}:latest"
echo ""

# ── 6. Terraform: rest of infrastructure ─────────────────────────────────────
echo "── Terraform: provisioning remaining infrastructure ──"
cd "$tf_dir"
terraform apply -auto-approve -input=false -var="image_tag=${image_tag}"
cd "$repo_root"
echo ""

# ── 7. Update task definition with the exact image tag ───────────────────────
echo "── Registering new ECS task definition ──"
current_task="$(aws ecs describe-task-definition \
  --task-definition "$task_family" \
  --query 'taskDefinition' \
  --output json)"

new_task_def="$(echo "$current_task" | python3 -c "
import json, sys
td = json.load(sys.stdin)
td['containerDefinitions'][0]['image'] = '${image_full}'
for k in ('taskDefinitionArn','revision','status','requiresAttributes',
          'placementConstraints','compatibilities','registeredAt','registeredBy'):
    td.pop(k, None)
print(json.dumps(td))
")"

new_task_arn="$(aws ecs register-task-definition \
  --cli-input-json "$new_task_def" \
  --query 'taskDefinition.taskDefinitionArn' \
  --output text)"

echo "  Task def: $new_task_arn"
echo ""

# ── 8. Deploy to ECS ─────────────────────────────────────────────────────────
echo "── Updating ECS service ──"
aws ecs update-service \
  --cluster "$ecs_cluster" \
  --service "$ecs_service" \
  --task-definition "$new_task_arn" \
  --output text >/dev/null

echo "  Waiting for service to stabilise (1-3 min)…"
aws ecs wait services-stable \
  --cluster "$ecs_cluster" \
  --services "$ecs_service"

# ── 9. Summary ───────────────────────────────────────────────────────────────
alb_dns="$(aws elbv2 describe-load-balancers \
  --names devops-agent-demo-demo-s4-alb \
  --query 'LoadBalancers[0].DNSName' \
  --output text)"
cd "$tf_dir"
mcp_https_endpoint="$(terraform output -raw mcp_https_endpoint)"
health_https_endpoint="$(terraform output -raw health_https_endpoint)"
devops_agent_sigv4_role_arn="$(terraform output -raw devops_agent_sigv4_role_arn)"
cd "$repo_root"

echo ""
echo "╔══════════════════════════════════════════════════════════════════╗"
echo "║   Deploy complete                                                ║"
echo "╠══════════════════════════════════════════════════════════════════╣"
echo "  Image tag  : $image_tag"
echo "  MCP HTTPS  : ${mcp_https_endpoint}"
echo "  Health HTTPS: ${health_https_endpoint}"
echo "  SigV4 role : ${devops_agent_sigv4_role_arn}"
echo "  Direct MCP : http://${alb_dns}:8080/mcp"
echo "╚══════════════════════════════════════════════════════════════════╝"
