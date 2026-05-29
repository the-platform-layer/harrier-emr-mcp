resource "aws_security_group" "harrier_tasks" {
  name        = "harrier-emr-mcp-tasks"
  description = "ECS Fargate tasks for Harrier MCP server"
  vpc_id      = var.vpc_id

  ingress {
    from_port       = var.harrier_port
    to_port         = var.harrier_port
    protocol        = "tcp"
    security_groups = [var.alb_sg_id]
    description     = "Allow inbound from ALB"
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
    description = "Allow all outbound (ECR pull, S3, AWS APIs)"
  }

  tags = local.tags
}

resource "aws_ecs_task_definition" "harrier" {
  family                   = "harrier-emr-mcp"
  cpu                      = var.task_cpu
  memory                   = var.task_memory
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  execution_role_arn       = aws_iam_role.harrier_execution.arn
  task_role_arn            = aws_iam_role.harrier_task.arn

  container_definitions = jsonencode([{
    name  = "harrier-mcp"
    image = "${aws_ecr_repository.harrier.repository_url}:${var.image_tag}"

    portMappings = [{
      containerPort = var.harrier_port
      protocol      = "tcp"
    }]

    environment = [
      { name = "HARRIER_MCP_TRANSPORT", value = "streamable-http" },
      { name = "HARRIER_MCP_HOST", value = "0.0.0.0" },
      { name = "HARRIER_MCP_PORT", value = tostring(var.harrier_port) },
      { name = "HARRIER_MCP_PATH", value = "/mcp" },
      { name = "AWS_REGION", value = var.aws_region },
      { name = "HARRIER_STORAGE_BACKEND", value = "s3" },
      { name = "HARRIER_S3_STORE_BUCKET", value = aws_s3_bucket.harrier_investigation_store.bucket },
      { name = "HARRIER_S3_STORE_PREFIX", value = var.investigation_store_prefix },
      { name = "HARRIER_ALLOW_PR_CREATION", value = "true" },
      { name = "HARRIER_PR_REPO_ALLOWLIST", value = var.pr_repo_allowlist },
    ]

    secrets = [
      { name = "HARRIER_GITHUB_TOKEN", valueFrom = aws_secretsmanager_secret.harrier_github_token.arn },
    ]

    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.harrier.name
        awslogs-region        = var.aws_region
        awslogs-stream-prefix = "ecs"
      }
    }

    healthCheck = {
      command     = ["CMD-SHELL", "curl -sf http://localhost:${var.harrier_port}/health || exit 1"]
      interval    = 30
      timeout     = 5
      retries     = 3
      startPeriod = 15
    }

    essential = true
  }])

  tags = local.tags
}

resource "aws_ecs_service" "harrier" {
  name            = "harrier-emr-mcp"
  cluster         = data.aws_ecs_cluster.existing.id
  task_definition = aws_ecs_task_definition.harrier.arn
  desired_count   = var.desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [aws_security_group.harrier_tasks.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.harrier.arn
    container_name   = "harrier-mcp"
    container_port   = var.harrier_port
  }

  deployment_maximum_percent         = 200
  deployment_minimum_healthy_percent = 100

  depends_on = [aws_lb_listener.harrier]

  lifecycle {
    # Task definition is updated via CI/CD deploy, not Terraform
    ignore_changes = [task_definition]
  }

  tags = local.tags
}
