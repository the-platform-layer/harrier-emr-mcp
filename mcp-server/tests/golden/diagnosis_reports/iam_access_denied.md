# Harrier Initial Diagnosis Report

> These are initial triage checks, not the final root-cause analysis. Harrier uses them to decide which area to investigate in detail next.
> These checks are the map for the next detailed investigation, not the final RCA.

## 1. Quick Readout

| Item | Result |
|---|---|
| Likely investigation path | 🛠️ Infrastructure |
| Most suspicious signal | `S3_ACCESS_DENIED` |
| Confidence | 🟢 High |
| Report phase | Initial triage, not final RCA |

## 2. Initial Triage Board

| Area | Status | Initial Read |
|---|---:|---|
| Infrastructure | 🔴 ISSUE | Initial triage found issue signals in S3 access. |
| Data | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Data. |
| Spark Runtime | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Spark Runtime. |
| Observability | ⚪ UNKNOWN | Some Observability checks had evidence, but other checks are still inconclusive. |
| Configuration | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Configuration. |

## 3. Visual Check Map

```text
Initial Triage
├─ Infrastructure 🔴 ISSUE
│  ├─ IAM role ⚪ UNKNOWN
│  ├─ S3 access 🔴 ISSUE
│  ├─ KMS access ⚪ UNKNOWN
│  ├─ Cluster capacity ⚪ UNKNOWN
│  ├─ HDFS/local storage ⚪ UNKNOWN
│  └─ Bootstrap actions ⚪ UNKNOWN
├─ Data ⚪ UNKNOWN
│  ├─ Input path ⚪ UNKNOWN
│  ├─ Input records/schema ⚪ UNKNOWN
│  ├─ SQL/database path ⚪ UNKNOWN
│  └─ Output path ⚪ UNKNOWN
├─ Spark Runtime ⚪ UNKNOWN
│  ├─ Driver ⚪ UNKNOWN
│  ├─ ResourceManager / YARN ⚪ UNKNOWN
│  ├─ Executors ⚪ UNKNOWN
│  ├─ Shuffle ⚪ UNKNOWN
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

### Evidence 1: 🔴 ISSUE S3 Access Denied

Source: `driver_logs` | Location: `s3://logs/emr/j-123/steps/s-123/stderr.gz` | Confidence: High

**Observed:** AccessDenied while reading s3://demo-bucket/raw/events.csv

**Interpretation:** S3 permissions prevent the job from reading or writing an object path.

**Why it matters:** s3 access denied can prevent the job from reaching or safely using runtime resources.

**Next check:** Inspect S3 bucket and prefix permissions for the EMR role.

### Evidence 2: 🟢 PASS No issue signal: Driver/executor logs

Source: `derived check` | Location: `not attached`

**Observed:** Harrier collected log evidence for the initial triage.

**Interpretation:** Initial triage did not find an issue signal for Driver/executor logs.

**Why it matters:** This helps narrow the detailed investigation away from this check for now.

**Next check:** Collect driver, executor, controller, and YARN container logs.

## 5. Log Excerpts

### Log Excerpt 1: driver log

Source: `s3://logs/emr/j-123/steps/s-123/stderr.gz`

Matched signal: AccessDenied while reading s3://demo-bucket/raw/events.csv.

```log
AccessDenied while reading s3://demo-bucket/raw/events.csv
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
| `infra.storage` | Infrastructure | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Check node local disks, HDFS capacity, and shuffle spill locations. |
| `observability.metrics` | Observability | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Collect CloudWatch metrics for the failure window. |
| `spark.dependencies` | Spark Runtime | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review Python modules, JARs, and classpath compatibility. |
| Additional checks | Mixed | 6 more UNKNOWN checks omitted from this preview. | Review the structured report. |

## 7. What Harrier Will Explore Next

1. Treat this as initial triage only; use the flagged checks to choose the detailed investigation path.
2. Deep-dive the Infrastructure checks that are marked ISSUE or WARN.
3. Resolve UNKNOWN checks by collecting the missing logs, metrics, or runtime diagnostics.

## 8. Plain-English Readout

The initial checks point first at Infrastructure. Harrier should deep-dive the checks marked ISSUE, then use the WARN and UNKNOWN checks to confirm whether the first signal is primary or secondary.
