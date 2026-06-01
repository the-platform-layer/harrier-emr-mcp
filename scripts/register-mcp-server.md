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

After registration, add the server to the target Agent Space and allowlist only:

- `harrier_start_emr_investigation`
- `harrier_get_investigation_report`
- `harrier_get_evidence`
- `harrier_prepare_pr`

Use a read-only Agent Space for investigation. Enable `harrier_prepare_pr` with `dry_run=false` only in a separate remediation Agent Space after the server-side PR gates are configured.

Smoke-test prompts:

```text
Use Harrier to investigate EMR cluster j-1234567890ABC in ap-southeast-2. Runtime is EMR on EC2. The failed step is s-1234567890ABC and the YARN application is application_1748300000000_0001.
```

```text
Use Harrier to investigate EMR Serverless application 00f1abcd2efg3hij in ap-southeast-2. The job run id is 00f1abcd2efg3hij-000001 and attempt is 1.
```

```text
Use Harrier to investigate EMR on EKS virtual cluster vc-1234567890abcdef0 in ap-southeast-2. The job run id is job-run-123, EKS cluster name is analytics-dev, and namespace is emr-jobs. Include Kubernetes pod evidence if available and warnings if it is not available.
```
