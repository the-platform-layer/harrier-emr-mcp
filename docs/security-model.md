# Security Model

Harrier reads EMR metadata, S3 archived logs, CloudWatch metrics, selected repository files, selected read-only database diagnostics, and IAM role metadata.

Harrier must not directly change IAM policies, DB schemas, EMR clusters, data, or production configuration.

Write-capable tools must be separately allowlisted. PR preview is the default behavior.

`harrier_prepare_pr` can create a GitHub PR only when all write gates pass:

- request includes `dry_run=false`
- request includes `allow_pr_creation=true`
- server config has `HARRIER_ALLOW_PR_CREATION=true`
- target repo appears in `HARRIER_PR_REPO_ALLOWLIST`
- GitHub token is available through `HARRIER_GITHUB_TOKEN` or `GITHUB_TOKEN`

PR creation creates a branch and commits generated files under `docs/harrier/`. Patch hints are committed as a generated patch-plan document unless a future hint format supports a machine-applicable, allowlisted edit. Harrier does not merge PRs.

For DB scenarios, Harrier may run read-only diagnostics and suggest PR-ready SQL migrations or Spark JDBC code/config changes. It must not execute schema changes, write data, kill sessions, or apply migrations directly.

For Airflow or MWAA orchestration scenarios, Harrier may suggest PR-ready DAG changes such as sensors, pools, `max_active_runs`, timeouts, EMR step argument wiring, or context artifact updates. It must not trigger DAGs, mutate Airflow Variables or Connections, or change production schedules directly.

For SQL plan scenarios, Harrier should prefer bounded read-only diagnostics such as `EXPLAIN (FORMAT JSON)` over `EXPLAIN ANALYZE` unless a query is known to be safe and bounded.

For long-running jobs, Harrier may inspect read-only Spark/YARN/EMR state, CloudWatch metrics, logs, Spark event evidence, repository code, and read-only DB diagnostics. It must not kill jobs, resize clusters, change Spark configuration, or apply database changes directly. Recommended changes should be PR-ready suggestions or explicit operator runbook steps.

For S3 log evidence, Harrier must read bounded byte ranges only, redact likely secrets before storing excerpts, and flag prompt-like text embedded in logs as untrusted evidence.
