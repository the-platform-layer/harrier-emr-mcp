# Harrier Initial Diagnosis Report

> These are initial triage checks, not the final root-cause analysis. Harrier uses them to decide which area to investigate in detail next.
> These checks are the map for the next detailed investigation, not the final RCA.

## 1. Quick Readout

| Item | Result |
|---|---|
| Likely investigation path | ☸️ Kubernetes |
| Most suspicious signal | `EKS_POD_PENDING` |
| Confidence | 🟢 High |
| Report phase | Initial triage, not final RCA |

## 2. Initial Triage Board

| Area | Status | Initial Read |
|---|---:|---|
| Infrastructure | ⚪ NOT CHECKED | Initial triage has not evaluated Infrastructure yet. |
| Data | ⚪ NOT CHECKED | Initial triage has not evaluated Data yet. |
| Kubernetes | 🔴 ISSUE | Initial triage found issue signals in Scheduling. |
| Spark Runtime | ⚪ NOT CHECKED | Initial triage has not evaluated Spark Runtime yet. |
| Observability | ⚪ NOT CHECKED | Some Observability checks had evidence, but other checks have not been evaluated yet. |
| Configuration | ⚪ NOT CHECKED | Initial triage has not evaluated Configuration yet. |

## 3. Visual Check Map

```text
Initial Triage
├─ Infrastructure ⚪ NOT CHECKED
│  ├─ Execution role / IRSA ⚪ NOT CHECKED
│  └─ Virtual cluster ⚪ NOT CHECKED
├─ Data ⚪ NOT CHECKED
│  ├─ Input path ⚪ NOT CHECKED
│  ├─ Input records/schema ⚪ NOT CHECKED
│  ├─ SQL/database path ⚪ NOT CHECKED
│  └─ Output path ⚪ NOT CHECKED
├─ Kubernetes 🔴 ISSUE
│  ├─ Namespace ⚪ NOT CHECKED
│  ├─ Driver pod ⚪ NOT CHECKED
│  ├─ Executor pods ⚪ NOT CHECKED
│  ├─ Image pull ⚪ NOT CHECKED
│  ├─ Scheduling 🔴 ISSUE
│  └─ Evictions ⚪ NOT CHECKED
├─ Spark Runtime ⚪ NOT CHECKED
│  ├─ Driver ⚪ NOT CHECKED
│  ├─ Executors ⚪ NOT CHECKED
│  ├─ Shuffle ⚪ NOT CHECKED
│  ├─ Memory ⚪ NOT CHECKED
│  └─ Dependencies ⚪ NOT CHECKED
├─ Observability ⚪ NOT CHECKED
│  ├─ S3 logs ⚪ NOT CHECKED
│  ├─ CloudWatch logs ⚪ NOT CHECKED
│  ├─ Kubernetes access 🟢 PASS
│  └─ EKS/Spark metrics ⚪ NOT CHECKED
└─ Configuration ⚪ NOT CHECKED
   ├─ Pod template/resources ⚪ NOT CHECKED
   └─ Spark configuration ⚪ NOT CHECKED
```

## 4. Evidence Cards

### Evidence 1: 🔴 ISSUE Eks Pod Pending

Source: `kubernetes` | Location: `kubernetes://analytics-dev/emr-jobs/pods/driver` | Confidence: High

**Observed:** pod=driver phase=Pending reason=Unschedulable

**Interpretation:** An EMR on EKS pod is pending or unschedulable instead of running.

**Why it matters:** eks pod pending can stop EMR on EKS before Spark gets a stable driver or executor pod.

**Next check:** Inspect pending pods, unschedulable reasons, and node resource pressure.

### Evidence 2: 🟢 PASS No issue signal: Kubernetes access

Source: `derived check` | Location: `not attached`

**Observed:** Harrier collected read-only Kubernetes pod evidence.

**Interpretation:** Initial triage did not find an issue signal for Kubernetes access.

**Why it matters:** This helps narrow the detailed investigation away from this check for now.

**Next check:** Confirm read-only Kubernetes pod diagnostics are available.

## 5. Log Excerpts

### Log Excerpt 1: EKS pod log

Source: `kubernetes://analytics-dev/emr-jobs/pods/driver`

Matched signal: EKS pod pending: pod driver phase=Pending pending_reason=Unschedulable.

```log
pod=driver phase=Pending reason=Unschedulable
```

## 6. Open Checks

| Area | Open Checks | Why Still Open | Confirmation Focus |
|---|---|---|---|
| Infrastructure | Execution role / IRSA, Virtual cluster | Initial triage has not evaluated 2 checks in this area yet. | Inspect the EMR on EKS execution role, IRSA, S3, and KMS permissions. Describe the EMR Containers virtual cluster and state. |
| Data | Input path, Output path, Input records/schema, SQL/database path | Initial triage has not evaluated 4 checks in this area yet. | Verify the referenced S3/table input exists for this run. Check whether the output path already exists or is blocked. Also review 2 other checks. |
| Kubernetes | Driver pod, Evictions, Executor pods, Image pull; +1 more | Initial triage has not evaluated 5 checks in this area yet. | Inspect driver pod phase, container status, and termination reason. Inspect pod eviction reasons and node pressure signals. Also review 3 other checks. |
| Spark Runtime | Dependencies, Driver, Executors, Memory; +1 more | Initial triage has not evaluated 5 checks in this area yet. | Review Python modules, JARs, images, and classpath compatibility. Review Spark driver logs and driver pod evidence. Also review 3 other checks. |
| Observability | CloudWatch logs, EKS/Spark metrics, S3 logs | Initial triage has not evaluated 3 checks in this area yet. | Confirm EMR on EKS CloudWatch logs are enabled and readable. Collect runtime metrics for the EMR on EKS job window when available. Also review 1 other check. |
| Configuration | Pod template/resources, Spark configuration | Initial triage has not evaluated 2 checks in this area yet. | Review pod template, requests, limits, and executor resources. Review Spark memory, shuffle, retry, and AQE configuration. |

## 7. What Harrier Will Explore Next

1. Treat this as initial triage only; use the flagged checks to choose the detailed investigation path.
2. Deep-dive the Kubernetes checks that are marked ISSUE or WARN.
3. Review NOT CHECKED items by collecting the missing logs, metrics, or runtime diagnostics.

## 8. Plain-English Readout

The initial checks point first at Kubernetes. Harrier should deep-dive the checks marked ISSUE, then use WARN, INCONCLUSIVE, and NOT CHECKED items to confirm whether the first signal is primary or secondary.
