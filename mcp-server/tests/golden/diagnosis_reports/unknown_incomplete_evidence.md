# Harrier Initial Diagnosis Report

> These are initial triage checks, not the final root-cause analysis. Harrier uses them to decide which area to investigate in detail next.
> These checks are the map for the next detailed investigation, not the final RCA.

## 1. Quick Readout

| Item | Result |
|---|---|
| Likely investigation path | ⚪ Not isolated yet |
| Most suspicious signal | `No single signal yet` |
| Confidence | ⚪ Low |
| Report phase | Initial triage, not final RCA |

## 2. Initial Triage Board

| Area | Status | Initial Read |
|---|---:|---|
| Infrastructure | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Infrastructure. |
| Data | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Data. |
| Kubernetes | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Kubernetes. |
| Spark Runtime | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Spark Runtime. |
| Observability | ⚪ UNKNOWN | Initial triage does not yet have enough evidence to evaluate Observability. |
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
├─ Kubernetes ⚪ UNKNOWN
│  ├─ Namespace ⚪ UNKNOWN
│  ├─ Driver pod ⚪ UNKNOWN
│  ├─ Executor pods ⚪ UNKNOWN
│  ├─ Image pull ⚪ UNKNOWN
│  ├─ Scheduling ⚪ UNKNOWN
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
│  ├─ Kubernetes access ⚪ UNKNOWN
│  └─ EKS/Spark metrics ⚪ UNKNOWN
└─ Configuration ⚪ UNKNOWN
   ├─ Pod template/resources ⚪ UNKNOWN
   └─ Spark configuration ⚪ UNKNOWN
```

## 4. Inconclusive Checks

| Check | Area | Why Inconclusive | What Would Confirm It |
|---|---|---|---|
| `observability.cloudwatch_logs` | Observability | LOGS_UNAVAILABLE: Log evidence was unavailable, unreadable, or not configured for this investigation. | Confirm EMR on EKS CloudWatch logs are enabled and readable. |
| `observability.s3_logs` | Observability | LOGS_UNAVAILABLE: Log evidence was unavailable, unreadable, or not configured for this investigation. | Confirm EMR on EKS S3 monitoring logs are enabled and readable. |
| `observability.metrics` | Observability | METRICS_UNAVAILABLE: Metric evidence was unavailable or incomplete for this investigation. | Collect runtime metrics for the EMR on EKS job window when available. |
| `kubernetes.driver_pod` | Kubernetes | KUBERNETES_ACCESS_UNAVAILABLE: Read-only Kubernetes pod diagnostics were unavailable or incomplete. | Inspect driver pod phase, container status, and termination reason. |
| `kubernetes.evictions` | Kubernetes | KUBERNETES_ACCESS_UNAVAILABLE: Read-only Kubernetes pod diagnostics were unavailable or incomplete. | Inspect pod eviction reasons and node pressure signals. |
| `kubernetes.executor_pods` | Kubernetes | KUBERNETES_ACCESS_UNAVAILABLE: Read-only Kubernetes pod diagnostics were unavailable or incomplete. | Inspect executor pod phase, restarts, evictions, and termination reasons. |
| `kubernetes.image_pull` | Kubernetes | KUBERNETES_ACCESS_UNAVAILABLE: Read-only Kubernetes pod diagnostics were unavailable or incomplete. | Inspect pod waiting reasons such as ImagePullBackOff or ErrImagePull. |
| `kubernetes.namespace` | Kubernetes | KUBERNETES_ACCESS_UNAVAILABLE: Read-only Kubernetes pod diagnostics were unavailable or incomplete. | Confirm the namespace exists and is usable by EMR on EKS. |
| `kubernetes.scheduling` | Kubernetes | KUBERNETES_ACCESS_UNAVAILABLE: Read-only Kubernetes pod diagnostics were unavailable or incomplete. | Inspect pending pods, unschedulable reasons, and node resource pressure. |
| `observability.kubernetes_access` | Observability | KUBERNETES_ACCESS_UNAVAILABLE: Read-only Kubernetes pod diagnostics were unavailable or incomplete. | Confirm read-only Kubernetes pod diagnostics are available. |
| `configuration.pod_template_resources` | Configuration | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review pod template, requests, limits, and executor resources. |
| `configuration.spark_config` | Configuration | EVIDENCE_INCOMPLETE: This check has not been evaluated yet. | Review Spark memory, shuffle, retry, and AQE configuration. |
| Additional checks | Mixed | 11 more UNKNOWN checks omitted from this preview. | Review the structured report. |

## 5. What Harrier Will Explore Next

1. Treat this as initial triage only; use the flagged checks to choose the detailed investigation path.
2. Resolve UNKNOWN checks by collecting the missing logs, metrics, or runtime diagnostics.

## 6. Plain-English Readout

The initial checks have not isolated a likely failure area yet. Harrier should collect the missing evidence listed in the inconclusive checks before making a final root-cause call.
