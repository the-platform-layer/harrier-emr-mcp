resource "aws_secretsmanager_secret" "harrier_github_token" {
  name        = "harrier/github-token"
  description = "GitHub token used by Harrier MCP for explicitly approved PR creation."

  tags = local.tags
}
