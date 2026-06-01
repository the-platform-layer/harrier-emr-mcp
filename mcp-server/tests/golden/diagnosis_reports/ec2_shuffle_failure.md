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

## 2. Initial Triage Board

| Area | Status | Initial Read |
|---|---:|---|
| Infrastructure | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Infrastructure. |
| Data | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Data. |
| Spark Runtime | 🔴 ISSUE | Initial triage found issue signals in Shuffle. |
| Observability | ⚪ UNKNOWN | Some Observability checks had evidence, but other checks are still inconclusive. |
| Configuration | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Configuration. |

## 3. Visual Check Map

```text
Initial Triage
├─ Infrastructure ⚪ UNKNOWN
│  ├─ IAM role ⚪ UNKNOWN
│  ├─ S3 access ⚪ UNKNOWN
│  ├─ KMS access ⚪ UNKNOWN
│  ├─ Cluster capacity ⚪ UNKNOWN
│  ├─ HDFS/local storage ⚪ UNKNOWN
│  └─ Bootstrap actions ⚪ UNKNOWN
├─ Data ⚪ UNKNOWN
│  ├─ Input path ⚪ UNKNOWN
│  ├─ Input records/schema ⚪ UNKNOWN
│  ├─ SQL/database path ⚪ UNKNOWN
│  └─ Output path ⚪ UNKNOWN
├─ Spark Runtime 🔴 ISSUE
│  ├─ Driver ⚪ UNKNOWN
│  ├─ ResourceManager / YARN ⚪ UNKNOWN
│  ├─ Executors ⚪ UNKNOWN
│  ├─ Shuffle 🔴 ISSUE
│  ├─ Memory ⚪ UNKNOWN
│  ├─ Dependencies ⚪ UNKNOWN
│  └─ Python worker ⚪ UNKNOWN
├─ Observability ⚪ UNKNOWN
│  ├─ Driver/executor logs 🟢 PASS
│  └─ CloudWatch metrics ⚪ UNKNOWN
└─ Configuration ⚪ UNKNOWN
   └─ Spark configuration ⚪ UNKNOWN
```

## 4. Evidence Cards

### Evidence 1: 🔴 ISSUE Shuffle Spill

Source: `executor_logs` | Location: `s3://logs/emr/j-123/containers/executor/stderr.gz` | Confidence: Medium-High

**Observed:** stage 14 started

**Interpretation:** Spark shuffle spill is slowing the job or exhausting local disk.

**Why it matters:** shuffle spill points to Spark execution behavior after the job started running.

**Next check:** Inspect shuffle spill, fetch failure, skew, and failed stage evidence.

### Evidence 2: 🟢 PASS No issue signal: Driver/executor logs

Source: `derived check` | Location: `not attached`

**Observed:** Harrier collected log evidence for the initial triage.

**Interpretation:** Initial triage did not find an issue signal for Driver/executor logs.

**Why it matters:** This helps narrow the detailed investigation away from this check for now.

**Next check:** Collect driver, executor, controller, and YARN container logs.

## 5. Log Excerpts

### Log Excerpt 1: executor log

Source: `s3://logs/emr/j-123/containers/executor/stderr.gz`

Matched signal: Task reported memory bytes spilled and disk bytes spilled..

```log
stage 14 started
Task reported memory bytes spilled and disk bytes spilled
task failed after retries
```

## 6. Inconclusive Checks

| Check | Area | Why Inconclusive | What Would Confirm It |
|---|---|---|---|
| `configuration.spark_config` | Configuration | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review Spark memory, shuffle, retry, and AQE configuration. |
| `data.input_path` | Data | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Verify the referenced S3/table input exists for this run. |
| `data.output_path` | Data | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Check whether the output path already exists or is blocked. |
| `data.records` | Data | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence. |
| `data.sql` | Data | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review SQL, JDBC, metastore, and database-side diagnostics. |
| `infra.bootstrap` | Infrastructure | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Inspect EMR bootstrap action logs and exit codes. |
| `infra.cluster_capacity` | Infrastructure | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review YARN pending containers and cluster resource availability. |
| `infra.iam` | Infrastructure | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Check the EMR EC2 instance profile and step execution permissions. |
| `infra.kms` | Infrastructure | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Verify KMS key policy and IAM permissions for encrypted inputs or outputs. |
| `infra.s3_access` | Infrastructure | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Inspect S3 bucket and prefix permissions for the EMR role. |
| `infra.storage` | Infrastructure | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Check node local disks, HDFS capacity, and shuffle spill locations. |
| `observability.metrics` | Observability | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Collect CloudWatch metrics for the failure window. |
| Additional checks | Mixed | 6 more UNKNOWN checks omitted from this preview. | Review the structured report. |

## 7. What Harrier Will Explore Next

1. Treat this as initial triage only; use the flagged checks to choose the detailed investigation path.
2. Deep-dive the Spark Runtime checks that are marked ISSUE or WARN.
3. Resolve UNKNOWN checks by collecting the missing logs, metrics, or runtime diagnostics.

## 8. Plain-English Readout

The initial checks point first at Spark Runtime. Harrier should deep-dive the checks marked ISSUE, then use the WARN and UNKNOWN checks to confirm whether the first signal is primary or secondary.
