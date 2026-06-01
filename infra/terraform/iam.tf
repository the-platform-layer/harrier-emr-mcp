# ECS task execution role — used by the ECS agent to pull images and write logs
resource "aws_iam_role" "harrier_execution" {
  name = "harrier-emr-mcp-task-execution"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })

  tags = local.tags
}

resource "aws_iam_role_policy_attachment" "harrier_execution" {
  role       = aws_iam_role.harrier_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "harrier_execution_secrets" {
  name = "harrier-emr-mcp-task-execution-secrets"
  role = aws_iam_role.harrier_execution.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "ReadContainerSecrets"
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue"]
      Resource = aws_secretsmanager_secret.harrier_github_token.arn
    }]
  })
}

# ECS task role — what the Harrier process itself can do
resource "aws_iam_role" "harrier_task" {
  name = "harrier-emr-mcp-task"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })

  tags = local.tags
}

resource "aws_iam_role_policy" "harrier_task" {
  name = "harrier-emr-mcp-task-policy"
  role = aws_iam_role.harrier_task.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "EMRRead"
        Effect = "Allow"
        Action = [
          "elasticmapreduce:DescribeCluster",
          "elasticmapreduce:ListSteps",
          "elasticmapreduce:DescribeStep",
          "elasticmapreduce:ListInstances",
          "elasticmapreduce:ListInstanceGroups",
        ]
        Resource = "*"
      },
      {
        Sid    = "EMRServerlessRead"
        Effect = "Allow"
        Action = [
          "emr-serverless:GetApplication",
          "emr-serverless:GetJobRun",
          "emr-serverless:ListJobRunAttempts",
        ]
        Resource = "*"
      },
      {
        Sid    = "EMRContainersRead"
        Effect = "Allow"
        Action = [
          "emr-containers:DescribeVirtualCluster",
          "emr-containers:DescribeJobRun",
          "emr-containers:ListJobRuns",
        ]
        Resource = "*"
      },
      {
        Sid    = "S3LogsRead"
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:ListBucket",
          "s3:GetBucketLocation",
        ]
        Resource = "*"
      },
      {
        Sid    = "InvestigationStoreWrite"
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:GetObject",
        ]
        Resource = "${aws_s3_bucket.harrier_investigation_store.arn}/${var.investigation_store_prefix}/*"
      },
      {
        Sid    = "CloudWatchMetrics"
        Effect = "Allow"
        Action = [
          "cloudwatch:GetMetricData",
          "cloudwatch:GetMetricStatistics",
          "cloudwatch:ListMetrics",
        ]
        Resource = "*"
      },
      {
        Sid    = "CloudWatchLogs"
        Effect = "Allow"
        Action = [
          "logs:GetLogEvents",
          "logs:FilterLogEvents",
          "logs:DescribeLogGroups",
          "logs:DescribeLogStreams",
        ]
        Resource = "*"
      },
      {
        Sid      = "BedrockInvoke"
        Effect   = "Allow"
        Action   = ["bedrock:InvokeModel"]
        Resource = "*"
      },
      {
        Sid      = "SecretsManager"
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = "arn:aws:secretsmanager:*:*:secret:harrier/*"
      },
    ]
  })
}
