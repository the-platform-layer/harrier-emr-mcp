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
| Infrastructure | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Infrastructure. |
| Data | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Data. |
| Kubernetes | 🔴 ISSUE | Initial triage found issue signals in Scheduling. |
| Spark Runtime | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Spark Runtime. |
| Observability | ⚪ UNKNOWN | Some Observability checks had evidence, but other checks are still inconclusive. |
| Configuration | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Configuration. |

## 3. Visual Check Map

```text
Initial Triage
├─ Infrastructure ⚪ UNKNOWN
│  ├─ Execution role / IRSA ⚪ UNKNOWN
│  └─ Virtual cluster ⚪ UNKNOWN
├─ Data ⚪ UNKNOWN
│  ├─ Input path ⚪ UNKNOWN
│  ├─ Input records/schema ⚪ UNKNOWN
│  ├─ SQL/database path ⚪ UNKNOWN
│  └─ Output path ⚪ UNKNOWN
├─ Kubernetes 🔴 ISSUE
│  ├─ Namespace ⚪ UNKNOWN
│  ├─ Driver pod ⚪ UNKNOWN
│  ├─ Executor pods ⚪ UNKNOWN
│  ├─ Image pull ⚪ UNKNOWN
│  ├─ Scheduling 🔴 ISSUE
│  └─ Evictions ⚪ UNKNOWN
├─ Spark Runtime ⚪ UNKNOWN
│  ├─ Driver ⚪ UNKNOWN
│  ├─ Executors ⚪ UNKNOWN
│  ├─ Shuffle ⚪ UNKNOWN
│  ├─ Memory ⚪ UNKNOWN
│  └─ Dependencies ⚪ UNKNOWN
├─ Observability ⚪ UNKNOWN
│  ├─ S3 logs ⚪ UNKNOWN
│  ├─ CloudWatch logs ⚪ UNKNOWN
│  ├─ Kubernetes access 🟢 PASS
│  └─ EKS/Spark metrics ⚪ UNKNOWN
└─ Configuration ⚪ UNKNOWN
   ├─ Pod template/resources ⚪ UNKNOWN
   └─ Spark configuration ⚪ UNKNOWN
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

Matched signal: EKS pod pending: pod driver phase=Pending pending_reason=Unschedulable..

```log
pod=driver phase=Pending reason=Unschedulable
```

## 6. Inconclusive Checks

| Check | Area | Why Inconclusive | What Would Confirm It |
|---|---|---|---|
| `configuration.pod_template_resources` | Configuration | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review pod template, requests, limits, and executor resources. |
| `configuration.spark_config` | Configuration | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review Spark memory, shuffle, retry, and AQE configuration. |
| `data.input_path` | Data | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Verify the referenced S3/table input exists for this run. |
| `data.output_path` | Data | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Check whether the output path already exists or is blocked. |
| `data.records` | Data | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence. |
| `data.sql` | Data | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review SQL, JDBC, metastore, and database-side diagnostics. |
| `infra.execution_role_irsa` | Infrastructure | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Inspect the EMR on EKS execution role, IRSA, S3, and KMS permissions. |
| `infra.virtual_cluster` | Infrastructure | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Describe the EMR Containers virtual cluster and state. |
| `kubernetes.driver_pod` | Kubernetes | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Inspect driver pod phase, container status, and termination reason. |
| `kubernetes.evictions` | Kubernetes | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Inspect pod eviction reasons and node pressure signals. |
| `kubernetes.executor_pods` | Kubernetes | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Inspect executor pod phase, restarts, evictions, and termination reasons. |
| `kubernetes.image_pull` | Kubernetes | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Inspect pod waiting reasons such as ImagePullBackOff or ErrImagePull. |
| Additional checks | Mixed | 9 more UNKNOWN checks omitted from this preview. | Review the structured report. |

## 7. What Harrier Will Explore Next

1. Treat this as initial triage only; use the flagged checks to choose the detailed investigation path.
2. Deep-dive the Kubernetes checks that are marked ISSUE or WARN.
3. Resolve UNKNOWN checks by collecting the missing logs, metrics, or runtime diagnostics.

## 8. Plain-English Readout

The initial checks point first at Kubernetes. Harrier should deep-dive the checks marked ISSUE, then use the WARN and UNKNOWN checks to confirm whether the first signal is primary or secondary.
