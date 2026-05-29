# MCP Tool Contracts

Production tools:

- `harrier_start_emr_investigation`
- `harrier_get_investigation_report`
- `harrier_get_evidence`
- `harrier_prepare_pr`

Demo scenario commands are not MCP tools in this repository.

## Server

Harrier uses the Python MCP SDK `FastMCP`.

Local default transport:

```text
streamable-http
```

Local default endpoint:

```text
http://127.0.0.1:8000/mcp
```

Override with:

```text
HARRIER_MCP_TRANSPORT
HARRIER_MCP_HOST
HARRIER_MCP_PORT
HARRIER_MCP_PATH
```

## `harrier_start_emr_investigation`

Current behavior: validates input, runs the available EMR/S3-log/CloudWatch collectors when enough context is provided, classifies structured evidence, generates rule-based recommendations, stores a local investigation report, and returns the current best root cause. Running jobs with normalized `diagnostic_signals` remain supported without requiring a terminal Spark failure.

Required input:

```text
account_id
region
cluster_id
```

Optional input:

```text
deploy_mode: client | cluster | unknown
job_state: running | completed | failed | unknown
application_id
step_id
time_window
repo
database_connection
diagnostic_signals
create_pr
```

Output:

```text
investigation_id
status
root_cause
evidence_summary
recommendations
next_tools
warnings
```

Deploy mode handling:

```text
client
cluster
unknown
```

`deploy_mode` defaults to `unknown`. Harrier should infer deploy mode from EMR step args, `spark-submit --deploy-mode`, Spark config, and log layout where possible.

`job_state` defaults to `unknown`. Harrier should infer whether the target step/application is still running from EMR step status, YARN application state, and available Spark evidence when the caller does not provide it.

`diagnostic_signals` is Harrier's normalized delay-evidence shape. Production collectors populate this internally from Spark/YARN/CloudWatch/S3-log/DB evidence; callers normally omit it. It may be supplied by tests or controlled demos while collector slices are being built.

Logging implications:

- In cluster mode, the Spark driver runs inside the YARN application container. Driver evidence is usually under YARN/container logs in the EMR S3 log archive.
- In client mode, the Spark driver runs on the submitting host, often the EMR primary node or Livy/session host. Driver evidence may appear in step/controller/Livy/primary-node logs rather than executor container logs.
- Executor logs still live under YARN/container logs in both modes.
- Harrier must report which log layout it used and warn when deploy mode cannot be inferred confidently.

Running job delay handling:

- A still-running job can be a valid investigation target even when no failure stack trace exists.
- Harrier should identify the current step/application, active or stalled stage, recent task behavior, and resource allocation state.
- Harrier should distinguish likely data delay from likely resource delay.
- Data-delay findings include `RUNNING_JOB_DATA_DELAY`, `RUNNING_JOB_DB_DELAY`, `DATA_SKEW`, and `SHUFFLE_SPILL`.
- Resource-delay findings include `RUNNING_JOB_RESOURCE_DELAY`, `CLUSTER_CAPACITY`, `MEMORY_OVERHEAD`, and `HDFS_FULL`.
- Recommendations can include Spark partitioning, join strategy, input filtering, JDBC bounds, SQL/index PR suggestions, Airflow/MWAA DAG changes, executor sizing, shuffle tuning, or cluster capacity runbook steps.

Current Slice behavior: when `job_state=running` and `diagnostic_signals` are present, Harrier applies deterministic rules and can return one of the running-job delay categories immediately. When collector context is provided, Harrier also stores a local investigation report containing evidence, findings, recommendations, timelines, and recoverable warnings.

Pattern classifier behavior:

- `harrier_mcp.analyzers.log_classifier.classify_evidence` accepts structured `EvidenceItem` records from collectors.
- It returns one or more canonical findings with category, severity, confidence, summary, affected component, and evidence IDs.
- It keeps an `UNKNOWN` fallback when evidence is present but no known pattern matches.
- First-class DB patterns include connectivity failures, lock waits, JDBC partition hotspots, large join spill, bad SQL plans, slow queries, and missing indexes.
- First-class long-running patterns include data-shape delay, cluster resource delay, and DB-side delay even when no terminal Spark failure exists yet.

## `harrier_get_investigation_report`

Current behavior: returns the locally stored report created by `harrier_start_emr_investigation`. If no report exists for the id, it returns a not-found placeholder with empty evidence, findings, and recommendations.

Required input:

```text
investigation_id
```

Optional input:

```text
format: json | markdown
```

## `harrier_get_evidence`

Current behavior: returns evidence from the locally stored investigation report, filtered by source type and severity.

Required input:

```text
investigation_id
```

Optional input:

```text
evidence_type
severity
```

Supported evidence types:

```text
driver_logs
executor_logs
controller_logs
metrics
spark
iam
code
db
all
```

DB-related findings include:

```text
DB_CONNECTION_FAILURE
DB_LOCK_TIMEOUT
DB_PARTITION_HOTSPOT
DB_LARGE_JOIN_SPILL
DB_BAD_SQL_PLAN
DB_QUERY_PERFORMANCE
DB_MISSING_INDEX
```

Harrier may suggest PR-ready SQL, Spark JDBC, or Airflow/MWAA DAG changes for DB findings, but it must never apply DB changes directly.

Long-running-job findings include:

```text
RUNNING_JOB_DATA_DELAY
RUNNING_JOB_RESOURCE_DELAY
RUNNING_JOB_DB_DELAY
```

## `harrier_prepare_pr`

Current behavior:

- `dry_run=true`: loads a local investigation report and returns a redacted PR preview without calling GitHub.
- `dry_run=false`: creates an allowlisted GitHub PR only when explicit request approval and server-side write gates are enabled.

Required input:

```text
investigation_id
repo
```

Optional input:

```text
recommendation_ids
dry_run
allow_pr_creation
```

`dry_run=false` requires:

```text
allow_pr_creation=true
HARRIER_ALLOW_PR_CREATION=true
HARRIER_PR_REPO_ALLOWLIST=owner/name[,owner/name]
HARRIER_GITHUB_TOKEN or GITHUB_TOKEN
```

When enabled, Harrier creates a branch from the base branch, creates or updates `docs/harrier/<investigation_id>.md`, creates `docs/harrier/<investigation_id>-patch-plan.md` when selected recommendations include patch hints, opens a pull request, and returns `pr_url`. It does not merge PRs.

Output includes:

```text
branch
files_to_change
diff_summary
pr_title
pr_body
pr_url
```

Responses include selected recommendation IDs, evidence IDs, validation steps, and rollback steps. Plaintext secret patterns are redacted before content is returned or committed.

PR-ready recommendation types include:

```text
SPARK_CONFIG
CODE
DEPENDENCY
IAM
KMS
DB
CLUSTER
DAG
RUNBOOK
```

`DAG` recommendations target Airflow or MWAA orchestration repositories. They may suggest sensors, pools, `max_active_runs`, `execution_timeout`, EMR step argument wiring, context artifact updates, or read-only preflight diagnostics. DAG recommendations are still patch-plan suggestions only; Harrier does not edit DAG source directly unless a future allowlisted machine-edit format is added.
