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

## 2. Initial Triage Board

| Area | Status | Initial Read |
|---|---:|---|
| Infrastructure | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Infrastructure. |
| Data | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Data. |
| Spark Runtime | 🔴 ISSUE | Initial triage found issue signals in Executor workers, Memory. |
| Observability | ⚪ UNKNOWN | Some Observability checks had evidence, but other checks are still inconclusive. |
| Configuration | 🟡 WARN | Initial triage found warning signals in Worker sizing. |

## 3. Visual Check Map

```text
Initial Triage
├─ Infrastructure ⚪ UNKNOWN
│  ├─ Execution role / S3 access ⚪ UNKNOWN
│  ├─ Serverless application ⚪ UNKNOWN
│  └─ Serverless job run ⚪ UNKNOWN
├─ Data ⚪ UNKNOWN
│  ├─ Input path ⚪ UNKNOWN
│  ├─ Input records/schema ⚪ UNKNOWN
│  ├─ SQL/database path ⚪ UNKNOWN
│  └─ Output path ⚪ UNKNOWN
├─ Spark Runtime 🔴 ISSUE
│  ├─ Driver worker ⚪ UNKNOWN
│  ├─ Executor workers 🔴 ISSUE
│  ├─ Shuffle ⚪ UNKNOWN
│  ├─ Memory 🔴 ISSUE
│  └─ Dependencies ⚪ UNKNOWN
├─ Observability ⚪ UNKNOWN
│  ├─ S3 logs ⚪ UNKNOWN
│  ├─ CloudWatch logs 🟢 PASS
│  └─ Serverless metrics ⚪ UNKNOWN
└─ Configuration 🟡 WARN
   ├─ Worker sizing 🟡 WARN
   └─ Monitoring configuration ⚪ UNKNOWN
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

Matched signal: Log contains an out-of-memory or YARN memory kill signal.. Truncated after omitting 1 line(s).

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

## 6. Inconclusive Checks

| Check | Area | Why Inconclusive | What Would Confirm It |
|---|---|---|---|
| `configuration.monitoring` | Configuration | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review S3 and CloudWatch monitoring configuration. |
| `data.input_path` | Data | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Verify the referenced S3/table input exists for this run. |
| `data.output_path` | Data | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Check whether the output path already exists or is blocked. |
| `data.records` | Data | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence. |
| `data.sql` | Data | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review SQL, JDBC, metastore, and database-side diagnostics. |
| `infra.application` | Infrastructure | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Describe the EMR Serverless application and state details. |
| `infra.execution_role` | Infrastructure | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Inspect the EMR Serverless job execution role and S3/KMS permissions. |
| `infra.job_run` | Infrastructure | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Describe the EMR Serverless job run and attempt state. |
| `observability.metrics` | Observability | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Collect EMR Serverless CloudWatch metrics for the failure window. |
| `observability.s3_logs` | Observability | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Confirm EMR Serverless S3 monitoring logs are enabled and readable. |
| `spark.dependencies` | Spark Runtime | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review Python modules, JARs, and classpath compatibility. |
| `spark.driver_worker` | Spark Runtime | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review EMR Serverless Spark driver logs and worker state. |
| Additional checks | Mixed | 1 more UNKNOWN checks omitted from this preview. | Review the structured report. |

## 7. What Harrier Will Explore Next

1. Treat this as initial triage only; use the flagged checks to choose the detailed investigation path.
2. Deep-dive the Spark Runtime checks that are marked ISSUE or WARN.
3. Resolve UNKNOWN checks by collecting the missing logs, metrics, or runtime diagnostics.

## 8. Plain-English Readout

The initial checks point first at Spark Runtime. Harrier should deep-dive the checks marked ISSUE, then use the WARN and UNKNOWN checks to confirm whether the first signal is primary or secondary.
