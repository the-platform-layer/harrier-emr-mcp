# Harrier EMR MCP Progress

Use this file as the handoff point between chats, sessions, and contributors.

Detailed implementation checklists live in [TASKS.md](TASKS.md).

## Current State

Status: Slice 5 complete.

Remote: https://github.com/the-platform-layer/harrier-emr-mcp

Last verified:

- Streamable HTTP MCP server skeleton exists using the Python MCP SDK `FastMCP`.
- Static MCP tool tests pass through direct handlers and the MCP server call path.
- Investigation input includes `job_state` for running/completed/failed/unknown jobs.
- Finding categories include running-job data, resource, and DB delay.
- Running-job delay classifier is implemented for normalized diagnostic signals.
- EMR collector is implemented with typed cluster, step, recent-step, deploy-mode, job-state, and warning outputs.
- S3 log collector is implemented with bounded reads, gzip support, deploy-mode-aware driver log selection, redaction, prompt-injection flagging, and pattern evidence.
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
- Long-running jobs are first-class investigation targets; Harrier should explain delay causes before a job fails.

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
| 1. MCP server with static tools | Done | harrier-emr-mcp | FastMCP registration exists for the four production tools only. |
| 4. EMR collector | Done | harrier-emr-mcp | Reads cluster/step metadata, infers deploy mode and job state, returns recoverable warnings. |
| 4A. Running job delay classifier | Done | harrier-emr-mcp | Classifies running data/resource/DB delay from normalized signals. |
| 5. S3 log collector | Done | harrier-emr-mcp | Discovers EMR S3 logs, reads bounded excerpts, redacts and flags suspicious text. |
| 6. Pattern classifier | Not started | harrier-emr-mcp | Rule-based categories first. |
| 7. CloudWatch metrics collector | Not started | harrier-emr-mcp | Honor five-minute EMR metric resolution. |
| 8. Recommendation engine v1 | Not started | harrier-emr-mcp | No direct production actions. |
| 9. End-to-end investigation | Not started | harrier-emr-mcp | Store local reports first, then DynamoDB/S3. |
| 11. PR preview generator | Not started | harrier-emr-mcp | `dry_run=true` first. |
| 13. DevOps Agent docs | Started | harrier-emr-mcp | Placeholder docs exist. |

## Next Session Start Here

Recommended next task:

1. Implement Slice 6: pattern classifier.
2. Use S3 log evidence signals and EMR step state as classifier inputs.
3. Return canonical finding categories with severity, confidence, and evidence IDs.
4. Keep `UNKNOWN` fallback for incomplete evidence.

## Open Questions

- Confirm exact AWS auth model for DevOps Agent to Harrier: SigV4, API key/token, or OAuth 2.0.
- Decide whether API Gateway or ALB is the first HTTP entry point in front of ECS Fargate.
- Decide local persistence shape for early integration tests before DynamoDB/S3.

## Useful Commands

```bash
cd /Users/pinakimukherjee/Documents/Workspace/harrier-emr-mcp/mcp-server
python3 -m pytest
python3 -m compileall harrier_mcp
../scripts/local-run.sh
```
