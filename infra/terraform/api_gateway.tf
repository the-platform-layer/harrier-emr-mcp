resource "aws_security_group" "api_gateway_vpc_link" {
  name        = "harrier-emr-mcp-api-gateway-vpc-link"
  description = "API Gateway VPC Link access to Harrier MCP ALB"
  vpc_id      = var.vpc_id

  egress {
    from_port   = var.alb_listener_port
    to_port     = var.alb_listener_port
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
    description = "Allow API Gateway VPC Link to reach the Harrier ALB listener"
  }

  tags = local.tags
}

resource "aws_security_group_rule" "alb_harrier_from_api_gateway" {
  type                     = "ingress"
  from_port                = var.alb_listener_port
  to_port                  = var.alb_listener_port
  protocol                 = "tcp"
  source_security_group_id = aws_security_group.api_gateway_vpc_link.id
  security_group_id        = var.alb_sg_id
  description              = "Harrier MCP traffic from API Gateway VPC Link"
}

resource "aws_apigatewayv2_vpc_link" "harrier" {
  name               = "harrier-emr-mcp"
  subnet_ids         = var.private_subnet_ids
  security_group_ids = [aws_security_group.api_gateway_vpc_link.id]

  tags = local.tags
}

resource "aws_apigatewayv2_api" "harrier" {
  name          = "harrier-emr-mcp"
  protocol_type = "HTTP"
  description   = "HTTPS SigV4 entry point for Harrier MCP"

  tags = local.tags
}

resource "aws_apigatewayv2_integration" "harrier_alb" {
  api_id                 = aws_apigatewayv2_api.harrier.id
  integration_type       = "HTTP_PROXY"
  integration_method     = "ANY"
  integration_uri        = aws_lb_listener.harrier.arn
  connection_type        = "VPC_LINK"
  connection_id          = aws_apigatewayv2_vpc_link.harrier.id
  payload_format_version = "1.0"
}

resource "aws_apigatewayv2_route" "mcp" {
  api_id             = aws_apigatewayv2_api.harrier.id
  route_key          = "ANY /mcp"
  target             = "integrations/${aws_apigatewayv2_integration.harrier_alb.id}"
  authorization_type = "AWS_IAM"
}

resource "aws_apigatewayv2_route" "mcp_proxy" {
  api_id             = aws_apigatewayv2_api.harrier.id
  route_key          = "ANY /mcp/{proxy+}"
  target             = "integrations/${aws_apigatewayv2_integration.harrier_alb.id}"
  authorization_type = "AWS_IAM"
}

resource "aws_apigatewayv2_route" "health" {
  api_id             = aws_apigatewayv2_api.harrier.id
  route_key          = "GET /health"
  target             = "integrations/${aws_apigatewayv2_integration.harrier_alb.id}"
  authorization_type = "NONE"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.harrier.id
  name        = "$default"
  auto_deploy = true

  tags = local.tags
}

resource "aws_iam_role" "devops_agent_mcp_invoke" {
  name = "harrier-emr-mcp-devops-agent-invoke"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "aidevops.amazonaws.com"
      }
      Action = "sts:AssumeRole"
      Condition = {
        StringEquals = {
          "aws:SourceAccount" = data.aws_caller_identity.current.account_id
        }
        ArnLike = {
          "aws:SourceArn" = "arn:aws:aidevops:${var.devops_agent_source_arn_region}:${data.aws_caller_identity.current.account_id}:service/*"
        }
      }
    }]
  })

  tags = local.tags
}

resource "aws_iam_role_policy" "devops_agent_mcp_invoke" {
  name = "harrier-emr-mcp-devops-agent-invoke"
  role = aws_iam_role.devops_agent_mcp_invoke.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid    = "InvokeHarrierMcp"
      Effect = "Allow"
      Action = [
        "execute-api:Invoke",
      ]
      Resource = [
        "${aws_apigatewayv2_api.harrier.execution_arn}/*/*/mcp",
        "${aws_apigatewayv2_api.harrier.execution_arn}/*/*/mcp/*",
      ]
    }]
  })
}
