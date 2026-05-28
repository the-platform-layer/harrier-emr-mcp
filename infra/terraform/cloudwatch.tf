resource "aws_cloudwatch_log_group" "harrier" {
  name              = "/ecs/harrier-emr-mcp"
  retention_in_days = 7
  tags              = local.tags
}
