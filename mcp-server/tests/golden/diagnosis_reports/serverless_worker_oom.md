# Harrier Initial Diagnosis Report

> These are initial triage checks, not the final root-cause analysis. Harrier uses them to decide which area to investigate in detail next.
> These checks are the map for the next detailed investigation, not the final RCA.

## 1. Quick Readout

| Item | Result |
|---|---|
| Likely investigation path | ⚡ Spark Runtime |
| Most suspicious signal | `EXECUTOR_OOM` |
| Confidence | 🟢 High |
| Report phase | Initial triage, not final RCA |

## 2. Check Status Details

| Check | Status | Area | Initial Read | Check ID |
|---|---:|---|---|---|
| Execution role / S3 access | ⚪ NOT CHECKED | Infrastructure | Inspect the EMR Serverless job execution role and S3/KMS permissions. | `infra.execution_role` |
| Serverless application | ⚪ NOT CHECKED | Infrastructure | Describe the EMR Serverless application and state details. | `infra.application` |
| Serverless job run | ⚪ NOT CHECKED | Infrastructure | Describe the EMR Serverless job run and attempt state. | `infra.job_run` |
| Input path | ⚪ NOT CHECKED | Data | Verify the referenced S3/table input exists for this run. | `data.input_path` |
| Input records/schema | ⚪ NOT CHECKED | Data | Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence. | `data.records` |
| SQL/database path | ⚪ NOT CHECKED | Data | Review SQL, JDBC, metastore, and database-side diagnostics. | `data.sql` |
| Output path | ⚪ NOT CHECKED | Data | Check whether the output path already exists or is blocked. | `data.output_path` |
| Driver worker | ⚪ NOT CHECKED | Spark Runtime | Review EMR Serverless Spark driver logs and worker state. | `spark.driver_worker` |
| Executor workers | 🔴 ISSUE | Spark Runtime | A Spark executor or worker ran out of memory. | `spark.executor_workers` |
| Shuffle | ⚪ NOT CHECKED | Spark Runtime | Inspect shuffle spill, fetch failure, skew, and failed stage evidence. | `spark.shuffle` |
| Memory | 🔴 ISSUE | Spark Runtime | A Spark executor or worker ran out of memory. | `spark.memory` |
| Dependencies | ⚪ NOT CHECKED | Spark Runtime | Review Python modules, JARs, and classpath compatibility. | `spark.dependencies` |
| S3 logs | ⚪ NOT CHECKED | Observability | Confirm EMR Serverless S3 monitoring logs are enabled and readable. | `observability.s3_logs` |
| CloudWatch logs | 🟢 PASS | Observability | Harrier collected CloudWatch log evidence for the initial triage. | `observability.cloudwatch_logs` |
| Serverless metrics | ⚪ NOT CHECKED | Observability | Collect EMR Serverless CloudWatch metrics for the failure window. | `observability.metrics` |
| Worker sizing | 🟡 WARN | Configuration | A Spark executor or worker ran out of memory. | `configuration.worker_sizing` |
| Monitoring configuration | ⚪ NOT CHECKED | Configuration | Review S3 and CloudWatch monitoring configuration. | `configuration.monitoring` |

## 3. Visual Check Map

```text
Initial Triage
├─ Infrastructure ⚪ NOT CHECKED
│  ├─ Execution role / S3 access ⚪ NOT CHECKED
│  ├─ Serverless application ⚪ NOT CHECKED
│  └─ Serverless job run ⚪ NOT CHECKED
├─ Data ⚪ NOT CHECKED
│  ├─ Input path ⚪ NOT CHECKED
│  ├─ Input records/schema ⚪ NOT CHECKED
│  ├─ SQL/database path ⚪ NOT CHECKED
│  └─ Output path ⚪ NOT CHECKED
├─ Spark Runtime 🔴 ISSUE
│  ├─ Driver worker ⚪ NOT CHECKED
│  ├─ Executor workers 🔴 ISSUE
│  ├─ Shuffle ⚪ NOT CHECKED
│  ├─ Memory 🔴 ISSUE
│  └─ Dependencies ⚪ NOT CHECKED
├─ Observability ⚪ NOT CHECKED
│  ├─ S3 logs ⚪ NOT CHECKED
│  ├─ CloudWatch logs 🟢 PASS
│  └─ Serverless metrics ⚪ NOT CHECKED
└─ Configuration 🟡 WARN
   ├─ Worker sizing 🟡 WARN
   └─ Monitoring configuration ⚪ NOT CHECKED
```

## 4. Evidence Cards

### Evidence 1: 🔴 ISSUE Executor Oom

Source: `executor_logs` | Location: `cloudwatch:///aws/emr-serverless/jobs/executor/stderr` | Confidence: High

**Observed:** executor 1 java.lang.OutOfMemoryError: Java heap space xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx ... [truncated]

**Interpretation:** A Spark executor or worker ran out of memory.

**Why it matters:** executor oom points to Spark execution behavior after the job started running.

**Next check:** Review executor worker logs, retries, and resource pressure.

### Evidence 2: 🟢 PASS No issue signal: CloudWatch logs

Source: `derived check` | Location: `not attached`

**Observed:** Harrier collected CloudWatch log evidence for the initial triage.

**Interpretation:** Initial triage did not find an issue signal for CloudWatch logs.

**Why it matters:** This helps narrow the detailed investigation away from this check for now.

**Next check:** Confirm EMR Serverless CloudWatch logs are enabled and readable.

## 5. Log Excerpts

### Log Excerpt 1: executor log

Source: `cloudwatch:///aws/emr-serverless/jobs/executor/stderr`

Matched signal: Log contains an out-of-memory or YARN memory kill signal. Truncated after omitting 1 line(s).

```log
executor 1 java.lang.OutOfMemoryError: Java heap space xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx ... [truncated]
task retry 1
task retry 2
task retry 3
task retry 4
task retry 5
executor terminated
job failed
```

## 6. Checks Requiring Follow-Up

| Area | Checks Not Fully Evaluated Yet | Why Follow-Up Is Needed | What Would Confirm It |
|---|---|---|---|
| Infrastructure | Serverless application, Execution role / S3 access, Serverless job run | Initial triage has not evaluated 3 checks in this area yet. | Describe the EMR Serverless application and state details. Inspect the EMR Serverless job execution role and S3/KMS permissions. Also review 1 other check. |
| Data | Input path, Output path, Input records/schema, SQL/database path | Initial triage has not evaluated 4 checks in this area yet. | Verify the referenced S3/table input exists for this run. Check whether the output path already exists or is blocked. Also review 2 other checks. |
| Spark Runtime | Dependencies, Driver worker, Shuffle | Initial triage has not evaluated 3 checks in this area yet. | Review Python modules, JARs, and classpath compatibility. Review EMR Serverless Spark driver logs and worker state. Also review 1 other check. |
| Observability | Serverless metrics, S3 logs | Initial triage has not evaluated 2 checks in this area yet. | Collect EMR Serverless CloudWatch metrics for the failure window. Confirm EMR Serverless S3 monitoring logs are enabled and readable. |
| Configuration | Monitoring configuration | Initial triage has not evaluated 1 check in this area yet. | Review S3 and CloudWatch monitoring configuration. |

## 7. What Harrier Will Explore Next

1. Treat this as initial triage only; use the flagged checks to choose the detailed investigation path.
2. Deep-dive the Spark Runtime checks that are marked ISSUE or WARN.
3. Review NOT CHECKED items by collecting the missing logs, metrics, or runtime diagnostics.

## 8. Plain-English Readout

The initial checks point first at Spark Runtime. Harrier should deep-dive the checks marked ISSUE, then use WARN, INCONCLUSIVE, and NOT CHECKED items to confirm whether the first signal is primary or secondary.
