# Allow Harrier traffic in on the existing ALB security group
resource "aws_security_group_rule" "alb_harrier_inbound" {
  type              = "ingress"
  from_port         = var.alb_listener_port
  to_port           = var.alb_listener_port
  protocol          = "tcp"
  cidr_blocks       = ["0.0.0.0/0"]
  security_group_id = var.alb_sg_id
  description       = "Harrier MCP traffic on port ${var.alb_listener_port}"
}

resource "aws_lb_target_group" "harrier" {
  name        = "harrier-emr-mcp"
  port        = var.harrier_port
  protocol    = "HTTP"
  vpc_id      = var.vpc_id
  target_type = "ip"

  health_check {
    path                = "/health"
    protocol            = "HTTP"
    matcher             = "200"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }

  tags = local.tags
}

resource "aws_lb_listener" "harrier" {
  load_balancer_arn = data.aws_lb.existing.arn
  port              = var.alb_listener_port
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.harrier.arn
  }

  tags = local.tags
}

resource "aws_lb_listener_rule" "harrier_root_validation" {
  listener_arn = aws_lb_listener.harrier.arn
  priority     = 10

  condition {
    path_pattern {
      values = ["/"]
    }
  }

  action {
    type = "fixed-response"

    fixed_response {
      content_type = "text/plain"
      message_body = "ok"
      status_code  = "200"
    }
  }

  tags = local.tags
}
