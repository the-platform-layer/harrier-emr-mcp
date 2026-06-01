# Harrier EMR MCP

Harrier is a headless MCP server for AWS DevOps Agent that adds deep Amazon EMR, Spark, and YARN troubleshooting intelligence.

AWS DevOps Agent is the user-facing interface. Harrier exposes MCP tools only; it does not provide a separate UI, chat surface, or operator workflow.

## Scope

Harrier supports Amazon EMR on EC2, EMR Serverless, and EMR on EKS:

- EMR cluster and step metadata
- EMR Serverless application and job-run metadata
- EMR Containers virtual-cluster and job-run metadata
- YARN application correlation
- S3 archived EMR, Serverless, and EKS logs
- CloudWatch EMR and Serverless metrics
- CloudWatch Logs for Serverless and EKS jobs
- optional read-only Kubernetes pod diagnostics for EMR on EKS
- Spark driver and executor/container log analysis
- Long-running Spark job delay diagnosis while a step/application is still running
- Evidence-backed RCA and PR-ready recommendations

The first running-job implementation uses normalized diagnostic signals and deterministic rules to distinguish data delay, resource delay, and DB-side delay. Later collector slices populate those signals directly from AWS and Spark evidence.

Slice 4 adds a boto3 EMR collector for cluster metadata, step metadata, recent steps, Spark deploy-mode inference, running job-state normalization, and recoverable AWS warning handling.

Slice 5 adds a bounded S3 EMR log collector. It discovers step, controller, driver, and executor/container logs, chooses driver-log layout from Spark deploy mode, samples byte ranges only, supports `.gz`, redacts secrets, flags prompt-injection text, and emits structured pattern evidence.

Slice 6 adds a deterministic pattern classifier for structured evidence. It covers S3/KMS access problems, missing S3 paths, driver and executor memory failures, executor loss, dependency errors, HDFS/storage pressure, Livy failures, bad input data, DB connectivity and lock issues, JDBC partition hotspots, large join spill, bad SQL plans, missing indexes, and long-running data/resource/DB delays.

Slice 7 adds a CloudWatch metrics collector for EMR on EC2. It queries `AWS/ElasticMapReduce` cluster metrics at the five-minute EMR datapoint resolution, summarizes trends, flags missing metrics as recoverable warnings, correlates metric windows with log timestamps, and emits derived resource/data-delay signals for later investigation wiring.

Slice 8 adds a rule-based recommendation engine for all finding categories. Recommendations are advisory or PR-preview-ready only; they include reasons, evidence references, validation steps, rollback steps, risk levels, and patch hints where safe.

Slice 9 wires the first end-to-end investigation path. `harrier_start_emr_investigation` validates input, calls the EMR collector, S3 log collector, CloudWatch metrics collector, pattern classifier, and recommendation engine, then stores a local report that `harrier_get_investigation_report` and `harrier_get_evidence` can read.

Slice 11 adds dry-run PR preview generation. `harrier_prepare_pr` loads a local investigation report, selects PR-ready recommendations, generates branch/file/diff/title/body preview metadata, includes evidence, validation, rollback context, and Spark/SQL/IAM/DAG patch hints, and redacts secrets before returning output.

Slice 12 adds GitHub PR creation for `dry_run=false`. The tool requires `allow_pr_creation=true`, `HARRIER_ALLOW_PR_CREATION=true`, an allowlisted `owner/repo` in `HARRIER_PR_REPO_ALLOWLIST`, and a GitHub token. It creates a branch, commits generated `docs/harrier/` report and patch-plan files, opens a PR, returns the PR URL, and never merges.

Slice 13 completes AWS DevOps Agent integration documentation and the Harrier troubleshooting skill. The docs cover Streamable HTTP registration, auth options, Agent Space setup, tool allowlisting, example prompts, PR flow, repo boundaries, prompt-injection handling, and secret safety.

Later slices add runtime-aware EMR Serverless and EMR on EKS collectors, log layouts, optional Kubernetes pod diagnostics, runtime-specific recommendations, and demo-lab validation coverage.

## Repository Boundary

This repo contains only the production MCP server, deployment infrastructure for the MCP, and AWS DevOps Agent integration documentation.

Demo infrastructure, Spark jobs, sample data, scenario runners, expected findings, and validation harnesses live in `harrier-emr-demo-lab`.

Track current build state in [PROGRESS.md](PROGRESS.md).

Track slice implementation tasks in [TASKS.md](TASKS.md).

Recurring issue findings and durable fixes are archived in [knowledgebase/](knowledgebase/). See [docs/known-issue-archive.md](docs/known-issue-archive.md) for the workflow that turns an `UNKNOWN` or recurring incident into a reviewed KB record, classifier rule, recommendation, demo scenario, and regression test.

## Deployment Target

Drop 1 deploys the MCP server to ECS Fargate behind the existing ALB, then exposes it through API Gateway HTTP API as an HTTPS MCP endpoint with AWS_IAM authorization for AWS DevOps Agent SigV4 registration.

## Local Development

```bash
cd mcp-server
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python3 -m pytest
```
