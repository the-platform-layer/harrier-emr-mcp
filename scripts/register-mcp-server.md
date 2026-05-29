# Register MCP Server

Register the deployed Harrier MCP endpoint in AWS DevOps Agent as a custom MCP server with Streamable HTTP transport.

Terraform exposes the values needed for registration:

```bash
cd infra/terraform
terraform output mcp_https_endpoint
terraform output devops_agent_sigv4_role_arn
terraform output devops_agent_sigv4_region
terraform output devops_agent_sigv4_service_name
```

Use these AWS DevOps Agent registration settings:

- Name: `harrier_emr_mcp`
- Endpoint URL: `mcp_https_endpoint`
- Authentication: AWS SigV4
- IAM role: `devops_agent_sigv4_role_arn`
- Region: `devops_agent_sigv4_region`
- Service name: `devops_agent_sigv4_service_name`, usually `execute-api`
