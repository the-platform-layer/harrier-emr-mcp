output "project" {
  value = local.project
}

output "ecr_repository_url" {
  description = "ECR repository URI — use this when tagging images"
  value       = aws_ecr_repository.harrier.repository_url
}

output "mcp_endpoint" {
  description = "Legacy direct Harrier MCP Streamable HTTP endpoint on the ALB"
  value       = "http://${data.aws_lb.existing.dns_name}:${var.alb_listener_port}/mcp"
}

output "mcp_https_endpoint" {
  description = "HTTPS Harrier MCP endpoint for AWS DevOps Agent registration"
  value       = "${aws_apigatewayv2_api.harrier.api_endpoint}/mcp"
}

output "health_endpoint" {
  description = "Legacy direct Harrier health check endpoint on the ALB"
  value       = "http://${data.aws_lb.existing.dns_name}:${var.alb_listener_port}/health"
}

output "health_https_endpoint" {
  description = "HTTPS Harrier health check endpoint through API Gateway"
  value       = "${aws_apigatewayv2_api.harrier.api_endpoint}/health"
}

output "devops_agent_sigv4_role_arn" {
  description = "IAM role for AWS DevOps Agent SigV4 MCP registration"
  value       = aws_iam_role.devops_agent_mcp_invoke.arn
}

output "devops_agent_sigv4_service_name" {
  description = "SigV4 service name for AWS DevOps Agent MCP registration"
  value       = "execute-api"
}

output "devops_agent_sigv4_region" {
  description = "SigV4 region for AWS DevOps Agent MCP registration"
  value       = var.aws_region
}

output "ecs_cluster" {
  value = data.aws_ecs_cluster.existing.cluster_name
}

output "ecs_service" {
  value = aws_ecs_service.harrier.name
}

output "task_family" {
  value = aws_ecs_task_definition.harrier.family
}

output "investigation_store_bucket" {
  description = "Durable S3 bucket used for Harrier investigation reports"
  value       = aws_s3_bucket.harrier_investigation_store.bucket
}

output "investigation_store_prefix" {
  description = "Durable S3 prefix used for Harrier investigation reports"
  value       = var.investigation_store_prefix
}

output "github_actions_role_arn" {
  description = "IAM role ARN for GitHub Actions OIDC — use as role-to-assume in the workflow"
  value       = aws_iam_role.github_actions.arn
}
