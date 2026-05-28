output "project" {
  value = local.project
}

output "ecr_repository_url" {
  description = "ECR repository URI — use this when tagging images"
  value       = aws_ecr_repository.harrier.repository_url
}

output "mcp_endpoint" {
  description = "Harrier MCP Streamable HTTP endpoint"
  value       = "http://${data.aws_lb.existing.dns_name}:${var.alb_listener_port}/mcp"
}

output "health_endpoint" {
  description = "Harrier health check endpoint"
  value       = "http://${data.aws_lb.existing.dns_name}:${var.alb_listener_port}/health"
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

output "github_actions_role_arn" {
  description = "IAM role ARN for GitHub Actions OIDC — use as role-to-assume in the workflow"
  value       = aws_iam_role.github_actions.arn
}
