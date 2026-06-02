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
| Infrastructure | ⚪ NOT CHECKED | Initial triage has not evaluated Infrastructure yet. |
| Data | ⚪ NOT CHECKED | Initial triage has not evaluated Data yet. |
| Spark Runtime | 🔴 ISSUE | Initial triage found issue signals in Shuffle. |
| Observability | ⚪ NOT CHECKED | Some Observability checks had evidence, but other checks have not been evaluated yet. |
| Configuration | ⚪ NOT CHECKED | Initial triage has not evaluated Configuration yet. |

## 3. Visual Check Map

```text
Initial Triage
├─ Infrastructure ⚪ NOT CHECKED
│  ├─ IAM role ⚪ NOT CHECKED
│  ├─ S3 access ⚪ NOT CHECKED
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

### Evidence 2: 🟢 PASS No issue signal: Driver/executor logs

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

## 6. Open Checks

| Area | Open Checks | Why Still Open | Confirmation Focus |
|---|---|---|---|
| Infrastructure | Bootstrap actions, Cluster capacity, IAM role, KMS access; +2 more | Initial triage has not evaluated 6 checks in this area yet. | Inspect EMR bootstrap action logs and exit codes. Review YARN pending containers and cluster resource availability. Also review 4 other checks. |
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
