# Harrier Initial Diagnosis Report

> These are initial triage checks, not the final root-cause analysis. Harrier uses them to decide which area to investigate in detail next.
> These checks are the map for the next detailed investigation, not the final RCA.

## 1. Quick Readout

| Item | Result |
|---|---|
| Likely investigation path | ⚡ Spark Runtime |
| Most suspicious signal | `SHUFFLE_SPILL` |
| Confidence | 🟡 Medium-High |
| Report phase | Initial triage, not final RCA |

## 2. Check Status Details

| Check | Status | Area | Initial Read | Check ID |
|---|---:|---|---|---|
| IAM role | ⚪ NOT CHECKED | Infrastructure | Check the EMR EC2 instance profile and step execution permissions. | `infra.iam` |
| S3 access | 🟢 PASS | Infrastructure | Harrier successfully read S3-hosted EMR log objects for this run. Application input/output S3 access remains a separate data-path check. | `infra.s3_access` |
| KMS access | ⚪ NOT CHECKED | Infrastructure | Verify KMS key policy and IAM permissions for encrypted inputs or outputs. | `infra.kms` |
| Cluster capacity | ⚪ NOT CHECKED | Infrastructure | Review YARN pending containers and cluster resource availability. | `infra.cluster_capacity` |
| HDFS/local storage | ⚪ NOT CHECKED | Infrastructure | Check node local disks, HDFS capacity, and shuffle spill locations. | `infra.storage` |
| Bootstrap actions | ⚪ NOT CHECKED | Infrastructure | Inspect EMR bootstrap action logs and exit codes. | `infra.bootstrap` |
| Input path | ⚪ NOT CHECKED | Data | Verify the referenced S3/table input exists for this run. | `data.input_path` |
| Input records/schema | ⚪ NOT CHECKED | Data | Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence. | `data.records` |
| SQL/database path | ⚪ NOT CHECKED | Data | Review SQL, JDBC, metastore, and database-side diagnostics. | `data.sql` |
| Output path | ⚪ NOT CHECKED | Data | Check whether the output path already exists or is blocked. | `data.output_path` |
| Driver | ⚪ NOT CHECKED | Spark Runtime | Review driver logs, exit reason, and Spark application events. | `spark.driver` |
| ResourceManager / YARN | ⚪ NOT CHECKED | Spark Runtime | Check YARN application state, container allocation, and queue pressure. | `spark.resource_manager` |
| Executors | ⚪ NOT CHECKED | Spark Runtime | Review executor logs, lost executor events, and task retry patterns. | `spark.executors` |
| Shuffle | 🔴 ISSUE | Spark Runtime | Spark shuffle spill is slowing the job or exhausting local disk. | `spark.shuffle` |
| Memory | ⚪ NOT CHECKED | Spark Runtime | Check driver/executor OOM, memory overhead, and GC pressure. | `spark.memory` |
| Dependencies | ⚪ NOT CHECKED | Spark Runtime | Review Python modules, JARs, and classpath compatibility. | `spark.dependencies` |
| Python worker | ⚪ NOT CHECKED | Spark Runtime | Inspect PySpark worker and UDF exception evidence. | `spark.python_worker` |
| Driver/executor logs | 🟢 PASS | Observability | Harrier collected log evidence for the initial triage. | `observability.logs` |
| CloudWatch metrics | ⚪ NOT CHECKED | Observability | Collect CloudWatch metrics for the failure window. | `observability.metrics` |
| Spark configuration | ⚪ NOT CHECKED | Configuration | Review Spark memory, shuffle, retry, and AQE configuration. | `configuration.spark_config` |

## 3. Visual Check Map

```text
Initial Triage
├─ Infrastructure ⚪ NOT CHECKED
│  ├─ IAM role ⚪ NOT CHECKED
│  ├─ S3 access 🟢 PASS
│  ├─ KMS access ⚪ NOT CHECKED
│  ├─ Cluster capacity ⚪ NOT CHECKED
│  ├─ HDFS/local storage ⚪ NOT CHECKED
│  └─ Bootstrap actions ⚪ NOT CHECKED
├─ Data ⚪ NOT CHECKED
│  ├─ Input path ⚪ NOT CHECKED
│  ├─ Input records/schema ⚪ NOT CHECKED
│  ├─ SQL/database path ⚪ NOT CHECKED
│  └─ Output path ⚪ NOT CHECKED
├─ Spark Runtime 🔴 ISSUE
│  ├─ Driver ⚪ NOT CHECKED
│  ├─ ResourceManager / YARN ⚪ NOT CHECKED
│  ├─ Executors ⚪ NOT CHECKED
│  ├─ Shuffle 🔴 ISSUE
│  ├─ Memory ⚪ NOT CHECKED
│  ├─ Dependencies ⚪ NOT CHECKED
│  └─ Python worker ⚪ NOT CHECKED
├─ Observability ⚪ NOT CHECKED
│  ├─ Driver/executor logs 🟢 PASS
│  └─ CloudWatch metrics ⚪ NOT CHECKED
└─ Configuration ⚪ NOT CHECKED
   └─ Spark configuration ⚪ NOT CHECKED
```

## 4. Evidence Cards

### Evidence 1: 🔴 ISSUE Shuffle Spill

Source: `executor_logs` | Location: `s3://logs/emr/j-123/containers/executor/stderr.gz` | Confidence: Medium-High

**Observed:** stage 14 started

**Interpretation:** Spark shuffle spill is slowing the job or exhausting local disk.

**Why it matters:** shuffle spill points to Spark execution behavior after the job started running.

**Next check:** Inspect shuffle spill, fetch failure, skew, and failed stage evidence.

### Evidence 2: 🟢 PASS No issue signal: S3 access

Source: `derived check` | Location: `not attached`

**Observed:** Harrier successfully read S3-hosted EMR log objects for this run. Application input/output S3 access remains a separate data-path check.

**Interpretation:** Initial triage did not find an issue signal for S3 access.

**Why it matters:** This helps narrow the detailed investigation away from this check for now.

**Next check:** Inspect S3 bucket and prefix permissions for the EMR role.

### Evidence 3: 🟢 PASS No issue signal: Driver/executor logs

Source: `derived check` | Location: `not attached`

**Observed:** Harrier collected log evidence for the initial triage.

**Interpretation:** Initial triage did not find an issue signal for Driver/executor logs.

**Why it matters:** This helps narrow the detailed investigation away from this check for now.

**Next check:** Collect driver, executor, controller, and YARN container logs.

## 5. Log Excerpts

### Log Excerpt 1: executor log

Source: `s3://logs/emr/j-123/containers/executor/stderr.gz`

Matched signal: Task reported memory bytes spilled and disk bytes spilled.

```log
stage 14 started
Task reported memory bytes spilled and disk bytes spilled
task failed after retries
```

## 6. Checks Requiring Follow-Up

| Area | Checks Not Fully Evaluated Yet | Why Follow-Up Is Needed | What Would Confirm It |
|---|---|---|---|
| Infrastructure | Bootstrap actions, Cluster capacity, IAM role, KMS access; +1 more | Initial triage has not evaluated 5 checks in this area yet. | Inspect EMR bootstrap action logs and exit codes. Review YARN pending containers and cluster resource availability. Also review 3 other checks. |
| Data | Input path, Output path, Input records/schema, SQL/database path | Initial triage has not evaluated 4 checks in this area yet. | Verify the referenced S3/table input exists for this run. Check whether the output path already exists or is blocked. Also review 2 other checks. |
| Spark Runtime | Dependencies, Driver, Executors, Memory; +2 more | Initial triage has not evaluated 6 checks in this area yet. | Review Python modules, JARs, and classpath compatibility. Review driver logs, exit reason, and Spark application events. Also review 4 other checks. |
| Observability | CloudWatch metrics | Initial triage has not evaluated 1 check in this area yet. | Collect CloudWatch metrics for the failure window. |
| Configuration | Spark configuration | Initial triage has not evaluated 1 check in this area yet. | Review Spark memory, shuffle, retry, and AQE configuration. |

## 7. What Harrier Will Explore Next

1. Treat this as initial triage only; use the flagged checks to choose the detailed investigation path.
2. Deep-dive the Spark Runtime checks that are marked ISSUE or WARN.
3. Review NOT CHECKED items by collecting the missing logs, metrics, or runtime diagnostics.

## 8. Plain-English Readout

The initial checks point first at Spark Runtime. Harrier should deep-dive the checks marked ISSUE, then use WARN, INCONCLUSIVE, and NOT CHECKED items to confirm whether the first signal is primary or secondary.
