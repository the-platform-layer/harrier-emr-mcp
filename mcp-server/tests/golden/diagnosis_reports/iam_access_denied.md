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

| Area | Open Checks | Why Still Open | Confirmation Focus |
|---|---|---|---|
| Infrastructure | Bootstrap actions, Cluster capacity, IAM role, KMS access; +1 more | Initial triage has not evaluated 5 checks in this area yet. | Inspect EMR bootstrap action logs and exit codes. Review YARN pending containers and cluster resource availability. Also review 3 other checks. |
| Data | Input path, Output path, Input records/schema, SQL/database path | Initial triage has not evaluated 4 checks in this area yet. | Verify the referenced S3/table input exists for this run. Check whether the output path already exists or is blocked. Also review 2 other checks. |
| Spark Runtime | Dependencies, Driver, Executors, Memory; +3 more | Initial triage has not evaluated 7 checks in this area yet. | Review Python modules, JARs, and classpath compatibility. Review driver logs, exit reason, and Spark application events. Also review 5 other checks. |
| Observability | CloudWatch metrics | Initial triage has not evaluated 1 check in this area yet. | Collect CloudWatch metrics for the failure window. |
| Configuration | Spark configuration | Initial triage has not evaluated 1 check in this area yet. | Review Spark memory, shuffle, retry, and AQE configuration. |

## 7. What Harrier Will Explore Next

1. Treat this as initial triage only; use the flagged checks to choose the detailed investigation path.
2. Deep-dive the Infrastructure checks that are marked ISSUE or WARN.
3. Resolve UNKNOWN checks by collecting the missing logs, metrics, or runtime diagnostics.

## 8. Plain-English Readout

The initial checks point first at Infrastructure. Harrier should deep-dive the checks marked ISSUE, then use the WARN and UNKNOWN checks to confirm whether the first signal is primary or secondary.
