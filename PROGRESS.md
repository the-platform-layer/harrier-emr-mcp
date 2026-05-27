# Harrier EMR MCP Progress

Use this file as the handoff point between chats, sessions, and contributors.

Detailed implementation checklists live in [TASKS.md](TASKS.md).

## Current State

Status: Slice 0 scaffold complete.

Remote: https://github.com/the-platform-layer/harrier-emr-mcp

Last verified:

- Static MCP tool tests pass.
- Python package compiles.
- Repo contains no demo infrastructure, scenario jobs, sample data, expected findings, or validation harness.

## Decisions

- AWS DevOps Agent is the only user-facing interface.
- Harrier is a headless MCP capability provider.
- Drop 1 targets Amazon EMR on EC2.
- Later drops target EMR Serverless and EMR on EKS.
- MCP deployment target is ECS Fargate behind an HTTP entry point for Streamable HTTP.
- Same-account AWS access is assumed for Drop 1.
- PR preview is default; real PR creation must be separately allowlisted.
- Demo assets live only in `harrier-emr-demo-lab`.

## Repo Boundary

This repo owns:

- MCP server implementation
- MCP tool contracts
- Analyzer and recommendation code
- Investigation/report persistence
- MCP deployment infrastructure
- AWS DevOps Agent integration docs
- Security, prompt-handling, and local-development docs
- Production MCP tests

This repo does not own:

- Demo EMR Terraform
- Demo Spark jobs
- Demo sample data
- Demo scenario runners
- Demo expected findings
- Demo validation harness

## Build Plan

| Slice | Status | Owner Repo | Notes |
| --- | --- | --- | --- |
| 0. Bootstrap repos | Done | both | Initial private repos created under `the-platform-layer`. |
| 1. MCP server with static tools | Started | harrier-emr-mcp | Static Python functions exist; real MCP transport still pending. |
| 4. EMR collector | Not started | harrier-emr-mcp | Use boto3 EMR client and botocore Stubber tests. |
| 5. S3 log collector | Not started | harrier-emr-mcp | Must stream bounded excerpts and redact before storage. |
| 6. Pattern classifier | Not started | harrier-emr-mcp | Rule-based categories first. |
| 7. CloudWatch metrics collector | Not started | harrier-emr-mcp | Honor five-minute EMR metric resolution. |
| 8. Recommendation engine v1 | Not started | harrier-emr-mcp | No direct production actions. |
| 9. End-to-end investigation | Not started | harrier-emr-mcp | Store local reports first, then DynamoDB/S3. |
| 11. PR preview generator | Not started | harrier-emr-mcp | `dry_run=true` first. |
| 13. DevOps Agent docs | Started | harrier-emr-mcp | Placeholder docs exist. |

## Next Session Start Here

Recommended next task:

1. Replace the static tool functions with a real Streamable HTTP MCP server skeleton.
2. Keep the four production tools only:
   - `harrier_start_emr_investigation`
   - `harrier_get_investigation_report`
   - `harrier_get_evidence`
   - `harrier_prepare_pr`
3. Add typed request/response models and tests for validation.
4. Do not add demo scenario tools to this repo.

## Open Questions

- Confirm exact AWS auth model for DevOps Agent to Harrier: SigV4, API key/token, or OAuth 2.0.
- Decide whether API Gateway or ALB is the first HTTP entry point in front of ECS Fargate.
- Decide local persistence shape for early integration tests before DynamoDB/S3.

## Useful Commands

```bash
cd /Users/pinakimukherjee/Documents/Workspace/harrier-emr-mcp/mcp-server
python3 -m pytest
python3 -m compileall harrier_mcp
```
