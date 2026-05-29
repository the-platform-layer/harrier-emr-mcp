variable "aws_region" {
  description = "AWS region for all resources"
  default     = "ap-southeast-2"
}

variable "devops_agent_source_arn_region" {
  description = "Region segment used in the DevOps Agent SourceArn trust condition. Use * when the Agent Space/control plane region may differ from the MCP/API Gateway region."
  default     = "*"
}

variable "vpc_id" {
  description = "VPC ID where the ECS service runs (devops-agent-demo VPC)"
  default     = "vpc-08b77bbf6e8dea3ce"
}

variable "private_subnet_ids" {
  description = "Private subnet IDs for ECS Fargate tasks"
  type        = list(string)
  default     = ["subnet-0e70a34dbac5b2ee8", "subnet-0b26b88995b4c8029", "subnet-00cc3dfda25619fd5"]
}

variable "ecs_cluster_name" {
  description = "Name of the existing ECS cluster"
  default     = "devops-agent-demo-demo-s4-cluster"
}

variable "alb_name" {
  description = "Name of the existing ALB"
  default     = "devops-agent-demo-demo-s4-alb"
}

variable "alb_sg_id" {
  description = "Security group ID of the existing ALB"
  default     = "sg-044af6f0d6c96d369"
}

variable "harrier_port" {
  description = "Port the Harrier container listens on"
  default     = 8000
}

variable "alb_listener_port" {
  description = "Port on the ALB for Harrier traffic"
  default     = 8080
}

variable "image_tag" {
  description = "Docker image tag to deploy (overridden by deploy script)"
  default     = "latest"
}

variable "task_cpu" {
  description = "ECS task CPU units (256, 512, 1024, 2048, 4096)"
  default     = 512
}

variable "task_memory" {
  description = "ECS task memory in MiB"
  default     = 1024
}

variable "desired_count" {
  description = "Number of ECS task replicas"
  default     = 1
}

variable "ecr_repository_name" {
  description = "Name of the ECR repository"
  default     = "harrier-emr-mcp"
}

variable "pr_repo_allowlist" {
  description = "Comma-separated GitHub repositories where Harrier may create PRs when explicitly requested."
  default     = "the-platform-layer/harrier-emr-demo-lab"
}

variable "investigation_store_prefix" {
  description = "S3 prefix used for durable Harrier investigation reports."
  default     = "investigations"
}

variable "investigation_report_retention_days" {
  description = "Number of days to retain durable Harrier investigation reports."
  default     = 14
}
