# Harrier EMR MCP Progress

Use this file as the handoff point between chats, sessions, and contributors.

Detailed implementation checklists live in [TASKS.md](TASKS.md).

## Current State

Status: Slice 28 complete; runtime-specific recommendations are implemented.

Remote: https://github.com/the-platform-layer/harrier-emr-mcp

Last verified:

- Streamable HTTP MCP server skeleton exists using the Python MCP SDK `FastMCP`.
- Static MCP tool tests pass through direct handlers and the MCP server call path.
- Investigation input includes `job_state` for running/completed/failed/unknown jobs.
- Finding categories include running-job data, resource, and DB delay.
- Running-job delay classifier is implemented for normalized diagnostic signals.
- EMR collector is implemented with typed cluster, step, recent-step, deploy-mode, job-state, and warning outputs.
- S3 log collector is implemented with bounded reads, gzip support, deploy-mode-aware driver log selection, redaction, prompt-injection flagging, and pattern evidence.
- Pattern classifier is implemented with deterministic categories for Spark/YARN, S3/KMS, dependency, HDFS, Livy, DB, SQL plan, and long-running delay evidence.
- CloudWatch metrics collector is implemented with five-minute EMR metric resolution, typed trend summaries, missing-metric warnings, log timestamp correlation, and derived resource/data delay flags.
- Recommendation engine is implemented with rule-based, advisory recommendations for all supported finding categories. Every recommendation includes type, reason, risk, pr_ready flag, validation steps, rollback steps, and patch hints where applicable. Runtime-aware recommendations add Serverless `JOB_CONFIG` and `OBSERVABILITY` patch-plan hints plus EKS `KUBERNETES` and `OBSERVABILITY` patch-plan hints without changing EC2 output. No recommendation mutates production directly.
- End-to-end investigation wiring is implemented: `harrier_start_emr_investigation` calls EMR, S3 logs, CloudWatch metrics, classifier, and recommendation engine, then stores a local report for `harrier_get_investigation_report` and `harrier_get_evidence`.
- PR preview generation is implemented for `dry_run=true`, loading local reports and returning branch name, files-to-change, diff summary, PR title, PR body, evidence IDs, validation steps, rollback steps, and redacted patch hints without calling GitHub. PR-ready suggestions now include first-class Airflow/MWAA DAG patch-plan guidance where orchestration changes are the durable fix.
- GitHub PR creation is implemented for `dry_run=false` behind explicit request approval, server configuration, and repository allowlisting.
- AWS DevOps Agent integration docs and Harrier troubleshooting skill are complete, including Streamable HTTP, auth options, Agent Space setup, tool allowlisting, example prompts, demo repo boundary, and prompt/secret safety guidance.
- Code analyzer is implemented with a narrow FileReader protocol, pattern scanning for collect/toPandas/coalesce/repartition/broadcast/join/JDBC/cache, Python and JVM stack trace mapping, missing dependency detection from log evidence, and synthesis of code evidence and code recommendations. The analyzer is strictly read-only and never modifies any file.
- IAM analyzer is implemented: parses S3 AccessDenied and KMS AccessDenied evidence, extracts bucket/prefix/key and KMS ARN, identifies EMR role (from explicit arg or evidence), and generates least-privilege IAM identity-based and KMS key policy recommendation JSON. Produces separate S3 (type=IAM) and KMS (type=KMS, two policy blocks) recommendations. Strictly advisory — never applies or modifies any policy.
- DB analyzer is implemented: read-only PostgreSQL diagnostics via `DBConnection` protocol (psycopg2 real adapter + mock for tests); queries pg_stat_activity, pg_locks, pg_stat_user_tables, and EXPLAIN (FORMAT JSON, ANALYZE false); detects lock contention, long-running queries, JDBC partition hotspots, large join/nested-loop spill, missing indexes, and sequential scans; maps to DB_CONNECTION_FAILURE, DB_LOCK_TIMEOUT, DB_PARTITION_HOTSPOT, DB_LARGE_JOIN_SPILL, DB_QUERY_PERFORMANCE, DB_MISSING_INDEX; all queries are SELECT-only; credential material is redacted; recommendations include PR-ready patch hints with rollback SQL.
- Bedrock reasoning layer is implemented: `refine_report` accepts a structured InvestigationReport, sends redacted evidence excerpts labelled [UNTRUSTED] to Amazon Bedrock (Claude 3.5 Sonnet on Bedrock), validates strict JSON output against `BedrockOutput` Pydantic model, runs safety checks for dangerous mutation phrases and plaintext secrets, discards hallucinated recommendation IDs, and never overwrites type/risk/pr_ready/patch_hint from the original rule-based output. Falls back transparently to the original report on any failure.
- Runtime-aware investigation input is implemented. `harrier_start_emr_investigation` accepts `runtime=emr_ec2|emr_serverless|emr_eks` plus typed `target` payloads. Legacy flat EC2 fields (`cluster_id`, `step_id`, `application_id`) remain supported; `application_id` is preserved as a deprecated alias for the clearer EC2 `yarn_application_id`. Serverless and EKS targets validate without requiring EC2 IDs, and non-EC2 requests are prevented from entering the EC2 collectors until runtime providers are added.
- Runtime provider routing is implemented. The current EMR on EC2 metadata, S3 log, CloudWatch metric, deploy-mode, job-state, warning, and timeline behavior now lives behind `EmrEc2Provider`. `RuntimeRouter` selects providers by request runtime. EMR Serverless uses its own metadata/log/metric provider, and EMR on EKS uses its own EMR Containers metadata plus S3/CloudWatch Logs provider. The classifier, recommendations, code analyzer, DB analyzer, Bedrock refinement, storage, and MCP response formatting remain runtime-neutral.
- Generic log collection foundations are implemented. Pattern scanning/redaction/prompt-injection checks now live in a shared log scanner used by the EC2 S3 collector and the new CloudWatch Logs collector. Runtime log layout strategies classify EC2, Serverless, and EKS S3/CloudWatch paths into normalized `LogSource` records without AWS calls. The EC2 S3 collector keeps its existing behavior while delegating object role classification to `EmrEc2LogLayout`.
- EMR Serverless metadata, log, and metric collection is implemented. Harrier reads Serverless application, job run, and retry-attempt metadata with `emr-serverless`, builds Serverless timeline events, discovers configured S3 and CloudWatch Logs destinations, scans bounded driver/executor log excerpts through the shared scanner, and collects one-minute `AWS/EMRServerless` CloudWatch metrics for running-job resource/data-delay evidence.
- EMR on EKS metadata, log, and optional Kubernetes pod diagnostics are implemented. Harrier reads virtual-cluster and job-run metadata with `emr-containers`, captures release label, execution role, state, retry fields when returned by the SDK, and monitoring configuration, then discovers configured S3 and CloudWatch Logs destinations for submitter, driver pod, and executor pod logs. When Kubernetes access is configured, Harrier inspects target-namespace pod phase, container state, restart count, OOMKilled, ImagePullBackOff, Evicted, and pending/unschedulable reasons. EKS metrics remain deferred with recoverable warnings.
- Runtime tool contracts and operator docs are refreshed. MCP contract docs now show required IDs, collector status, read permissions, and prompt examples for EC2, Serverless, and EKS. Architecture docs include the runtime capability matrix and EKS roadmap. The security model now covers `emr-serverless`, `emr-containers`, CloudWatch Logs, and optional read-only Kubernetes diagnostics.
- End-to-end pipeline includes optional code analyzer, optional DB analyzer, deterministic classifier/recommendation generation, and optional Bedrock report refinement before report persistence.
- Python package compiles.
- Unit test suite passes with 513 tests.
- Ruff lint passes.
- Repo contains no demo infrastructure, scenario jobs, sample data, expected findings, or validation harness.

## Decisions

- AWS DevOps Agent is the only user-facing interface.
- Harrier is a headless MCP capability provider.
- Drop 1 targets Amazon EMR on EC2.
- Later drops target EMR Serverless and EMR on EKS.
- MCP deployment target is ECS Fargate behind an HTTP entry point for Streamable HTTP.
- Same-account AWS access is assumed for Drop 1.
- PR preview is default; real PR creation must be separately allowlisted.
- Real PR creation creates a branch, commits generated `docs/harrier/` report and patch-plan files, opens a PR, returns the PR URL, and never merges.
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
| 6. Pattern classifier | Done | harrier-emr-mcp | Classifies structured evidence into canonical finding categories with confidence and severity. |
| 7. CloudWatch metrics collector | Done | harrier-emr-mcp | Summarizes EMR CloudWatch metrics and emits resource/data-delay flags. |
| 8. Recommendation engine v1 | Done | harrier-emr-mcp | Rule-based, advisory recommendations for all supported finding categories. |
| 9. End-to-end investigation | Done | harrier-emr-mcp | Wires collectors, classifier, recommendations, local reports, and evidence reads. |
| 11. PR preview generator | Done | harrier-emr-mcp | Generates redacted dry-run PR previews from local reports. |
| 12. GitHub PR creator | Done | harrier-emr-mcp | Creates allowlisted GitHub PRs with generated Harrier report and patch plan; mocked API tests pass. |
| 13. DevOps Agent docs | Done | harrier-emr-mcp | Integration doc and troubleshooting skill cover registration, Agent Space setup, tool allowlisting, examples, and safety. |
| 15. Code analyzer | Done | harrier-emr-mcp | Fetches Spark job source and dependency files via GitHub; scans for collect/toPandas/coalesce/join/JDBC/cache patterns; maps Python and JVM stack traces; detects missing dependencies from log evidence; returns code evidence and code recommendations. Strictly read-only. |
| 16. IAM analyzer | Done | harrier-emr-mcp | Parses S3 AccessDenied and KMS AccessDenied evidence; extracts bucket/prefix/key and KMS ARN; identifies EMR role; generates least-privilege IAM and KMS policy recommendation JSON. Advisory only. |
| 17. DB analyzer | Done | harrier-emr-mcp | Read-only PostgreSQL diagnostics: pg_stat_activity, lock tree, table stats, EXPLAIN (SELECT only); detects lock contention, long queries, JDBC partition hotspots, missing indexes, join spill; all SELECT-only queries; credential redaction; PR-ready recommendations with rollback SQL. |
| 18. Bedrock reasoning layer | Done | harrier-emr-mcp | Refines InvestigationReport with Bedrock Claude; [UNTRUSTED] evidence excerpts; strict JSON output validated with Pydantic; safety checks block dangerous mutations and plaintext secrets; hallucinated IDs discarded; type/risk/pr_ready/patch_hint immutable; transparent fallback on any failure. |
| 21. Runtime-aware input model | Done | harrier-emr-mcp | Adds `runtime` and typed EC2/Serverless/EKS targets while preserving the legacy flat EC2 request shape. Non-EC2 targets validate but are held out of EC2 collectors until runtime providers are implemented. |
| 22. Runtime provider interface | Done | harrier-emr-mcp | Adds `RuntimeProvider`, normalized runtime collection models, `RuntimeRouter`, and `EmrEc2Provider` around the existing EC2 collectors. Unsupported runtimes use pending providers until their slices add real collection. |
| 23. Generic log collection layer | Done | harrier-emr-mcp | Adds normalized `LogSource`, shared log scanner, EC2/Serverless/EKS log layout strategies, and bounded CloudWatch Logs collection. Existing EC2 S3 log behavior is preserved. |
| 24. EMR Serverless metadata/log provider | Done | harrier-emr-mcp | Adds `EmrServerlessCollector`, `EmrServerlessProvider`, generic S3 log-source collection, Serverless S3/CloudWatch log discovery, timeline events, and stubbed end-to-end Serverless provider tests. |
| 25. EMR Serverless CloudWatch metrics | Done | harrier-emr-mcp | Adds `EmrServerlessMetricsCollector`, one-minute Serverless app/job-worker metric collection, resource/data-delay derived flags, metric evidence, provider wiring, and stubbed metric tests. |
| 26. EMR on EKS metadata/log provider | Done | harrier-emr-mcp | Adds EMR Containers virtual-cluster/job-run metadata, monitoring config extraction, S3/CloudWatch log discovery, and EKS provider routing. |
| 27. EKS pod/Kubernetes diagnostics | Done | harrier-emr-mcp | Adds optional read-only Kubernetes pod status, restart, OOMKilled, ImagePullBackOff, Evicted, and scheduling evidence with EKS-specific findings. |
| 28. Runtime-specific recommendations | Done | harrier-emr-mcp | Adds `JOB_CONFIG`, `OBSERVABILITY`, and `KUBERNETES` recommendation types with Serverless/EKS validation, rollback, and patch-plan hints while preserving EC2 behavior. |
| 29. Tool contract and docs refresh | Done | harrier-emr-mcp | Documents runtime IDs, permissions, Agent prompt examples, architecture capability matrix, and security model updates for Serverless, EKS, logs, and optional Kubernetes access. |
| 30. Demo lab Serverless scenarios | Pending | harrier-emr-demo-lab | Add EMR Serverless Terraform, submission script, scenarios, expected findings, and validation harness support. |
| 31. Demo lab EKS scenarios | Pending | harrier-emr-demo-lab | Add/document EKS prerequisite, virtual cluster setup, job submission, scenarios, expected findings, and validation harness support. |

## Next Session Start Here

Recommended next task:

1. Close the remaining live-validation gap in Slice 30 by applying the Serverless demo lab and validating one real failure through Harrier.
2. Implement Slice 31 in `harrier-emr-demo-lab`: add or document EKS prerequisites, virtual cluster setup, job submission, scenarios, expected findings, and validation harness support.

## Open Questions

- Confirm exact AWS auth model for DevOps Agent to Harrier: SigV4, API key/token, or OAuth 2.0.
- Decide whether API Gateway or ALB is the first HTTP entry point in front of ECS Fargate.
- Decide local persistence shape for early integration tests before DynamoDB/S3.

## Useful Commands

```bash
cd /Users/pinakimukherjee/Documents/Workspace/harrier-emr-mcp/mcp-server
python3 -m pytest
python3 -m compileall harrier_mcp
python3 -m ruff check .
../scripts/local-run.sh
```
