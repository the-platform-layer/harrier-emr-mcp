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
runtime-specific target
```

Optional input:

```text
runtime: emr_ec2 | emr_serverless | emr_eks
target
deploy_mode: client | cluster | unknown
job_state: running | completed | failed | unknown
cluster_id
yarn_application_id
application_id
step_id
time_window
repo
database_connection
diagnostic_signals
create_pr
```

`runtime` defaults to `emr_ec2` for backward compatibility.

Runtime target matrix:

| Runtime | Required IDs | Optional IDs/context | Collector status |
| --- | --- | --- | --- |
| `emr_ec2` | `account_id`, `region`, `cluster_id` | `step_id`, `yarn_application_id`, `deploy_mode`, `time_window` | Metadata, S3 logs, and CloudWatch metrics implemented. |
| `emr_serverless` | `account_id`, `region`, `target.serverless_application_id`, `target.job_run_id` | `target.attempt`, `time_window` | Metadata, S3 logs, CloudWatch Logs, and CloudWatch metrics implemented. |
| `emr_eks` | `account_id`, `region`, `target.virtual_cluster_id`, `target.job_run_id` | `target.eks_cluster_name`, `target.namespace`, `time_window` | Metadata, S3 logs, CloudWatch Logs, and optional Kubernetes pod diagnostics implemented. |

Legacy EMR on EC2 callers may continue to send the flat shape:

```json
{
  "account_id": "111122223333",
  "region": "ap-southeast-2",
  "cluster_id": "j-1234567890ABC",
  "step_id": "s-1234567890ABC",
  "application_id": "application_1748300000000_0001"
}
```

New callers should prefer the runtime-aware target shape:

```json
{
  "account_id": "111122223333",
  "region": "ap-southeast-2",
  "runtime": "emr_ec2",
  "target": {
    "cluster_id": "j-1234567890ABC",
    "step_id": "s-1234567890ABC",
    "yarn_application_id": "application_1748300000000_0001"
  }
}
```

EMR Serverless target shape:

```json
{
  "account_id": "111122223333",
  "region": "ap-southeast-2",
  "runtime": "emr_serverless",
  "target": {
    "serverless_application_id": "00f1abcd2efg3hij",
    "job_run_id": "00f1abcd2efg3hij-000001",
    "attempt": 1
  }
}
```

EMR on EKS target shape:

```json
{
  "account_id": "111122223333",
  "region": "ap-southeast-2",
  "runtime": "emr_eks",
  "target": {
    "virtual_cluster_id": "vc-1234567890abcdef0",
    "job_run_id": "job-run-123",
    "eks_cluster_name": "analytics-dev",
    "namespace": "emr-jobs"
  }
}
```

EMR Serverless requests collect Serverless application/job metadata plus configured S3, CloudWatch Logs, and CloudWatch metric evidence. When `time_window` is supplied, Harrier queries `AWS/EMRServerless` metrics and may return running-job resource/data-delay evidence. EMR on EKS requests collect EMR Containers virtual-cluster/job metadata plus configured S3 and CloudWatch Logs. If Kubernetes access is configured, EKS requests also inspect target-namespace pod state; if it is not configured, Harrier returns a recoverable warning and continues with EMR/log evidence.

`application_id` is retained as a deprecated EC2 alias for `yarn_application_id`. Do not use it for EMR Serverless application IDs.

AWS read permissions by runtime:

| Runtime | Required read permissions |
| --- | --- |
| `emr_ec2` | `elasticmapreduce:DescribeCluster`, `elasticmapreduce:DescribeStep`, `elasticmapreduce:ListInstanceGroups`, `elasticmapreduce:ListSteps`, `s3:ListBucket`, `s3:GetObject`, `cloudwatch:GetMetricStatistics` |
| `emr_serverless` | `emr-serverless:GetApplication`, `emr-serverless:GetJobRun`, `emr-serverless:ListJobRunAttempts`, `s3:ListBucket`, `s3:GetObject`, `logs:DescribeLogStreams`, `logs:GetLogEvents`, `cloudwatch:GetMetricStatistics` |
| `emr_eks` | `emr-containers:DescribeJobRun`, `emr-containers:ListJobRuns`, `emr-containers:DescribeVirtualCluster`, `s3:ListBucket`, `s3:GetObject`, `logs:DescribeLogStreams`, `logs:GetLogEvents`. Optional Kubernetes diagnostics require read-only `get`, `list`, and `watch` access to pods and events in the target namespace. |

Permission and missing-resource behavior is recoverable unless the request itself is invalid. Harrier should return a completed investigation with warnings when an AWS collector receives `AccessDenied`, `ResourceNotFound`, missing logs, missing metrics, or missing Kubernetes access. The `warnings` field is part of the Agent-facing contract and should be shown to operators when evidence is incomplete.

EKS Kubernetes diagnostics are optional. Harrier first tries the Python Kubernetes client, then falls back to `kubectl` when it is available on `PATH`. If neither path has readable cluster configuration, EKS investigations continue with EMR Containers, S3, and CloudWatch evidence only.

AWS DevOps Agent prompt examples:

EMR on EC2 failed step:

```text
Use Harrier to investigate EMR cluster j-1234567890ABC in ap-southeast-2. Runtime is EMR on EC2. The failed step is s-1234567890ABC and the YARN application is application_1748300000000_0001. Include supporting evidence, confidence, and whether a dry-run PR-ready fix is available.
```

EMR Serverless failed job:

```text
Use Harrier to investigate EMR Serverless application 00f1abcd2efg3hij in ap-southeast-2. The job run id is 00f1abcd2efg3hij-000001 and attempt is 1. Use the window 2026-05-30T01:00:00Z to 2026-05-30T01:30:00Z. Tell me the likely Spark root cause and cite driver, executor, or metric evidence.
```

EMR on EKS job run:

```text
Use Harrier to investigate EMR on EKS virtual cluster vc-1234567890abcdef0 in ap-southeast-2. The job run id is job-run-123, EKS cluster name is analytics-dev, and namespace is emr-jobs. Return the current finding, EMR Containers metadata, driver/executor evidence, Kubernetes pod evidence if available, and any recoverable warnings.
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
JOB_CONFIG
OBSERVABILITY
KUBERNETES
RUNBOOK
```

`DAG` recommendations target Airflow or MWAA orchestration repositories. They may suggest sensors, pools, `max_active_runs`, `execution_timeout`, EMR step argument wiring, context artifact updates, or read-only preflight diagnostics. DAG recommendations are still patch-plan suggestions only; Harrier does not edit DAG source directly unless a future allowlisted machine-edit format is added.

Runtime-specific recommendation types are also patch-plan suggestions:

- `JOB_CONFIG` targets EMR Serverless job/application configuration such as worker sizing, executor memory/cores, dynamic allocation, and maximum capacity.
- `OBSERVABILITY` targets S3 and CloudWatch Logs enablement for EMR Serverless and EMR on EKS.
- `KUBERNETES` targets EMR on EKS pod templates, resource requests/limits, scheduling constraints, image tags, and dependency packaging.
