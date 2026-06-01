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

Matched signal: Task reported memory bytes spilled and disk bytes spilled.

```log
stage 14 started
Task reported memory bytes spilled and disk bytes spilled
task failed after retries
```

## 6. Inconclusive Checks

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
3. Resolve UNKNOWN checks by collecting the missing logs, metrics, or runtime diagnostics.

## 8. Plain-English Readout

The initial checks point first at Spark Runtime. Harrier should deep-dive the checks marked ISSUE, then use the WARN and UNKNOWN checks to confirm whether the first signal is primary or secondary.
