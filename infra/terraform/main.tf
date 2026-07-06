terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.53"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

locals {
  project = "harrier-emr-mcp"
  tags = {
    Project     = "harrier-emr-mcp"
    Environment = "demo"
    ManagedBy   = "terraform"
  }
}

data "aws_caller_identity" "current" {}

# Reference the existing devops-agent-demo ECS cluster
data "aws_ecs_cluster" "existing" {
  cluster_name = var.ecs_cluster_name
}

# Reference the existing ALB
data "aws_lb" "existing" {
  name = var.alb_name
}
