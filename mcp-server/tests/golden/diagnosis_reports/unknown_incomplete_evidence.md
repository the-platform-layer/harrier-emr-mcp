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

## 2. Check Status Details

| Check | Status | Area | Initial Read | Check ID |
|---|---:|---|---|---|
| Execution role / IRSA | ⚪ NOT CHECKED | Infrastructure | Inspect the EMR on EKS execution role, IRSA, S3, and KMS permissions. | `infra.execution_role_irsa` |
| Virtual cluster | ⚪ NOT CHECKED | Infrastructure | Describe the EMR Containers virtual cluster and state. | `infra.virtual_cluster` |
| Input path | ⚪ NOT CHECKED | Data | Verify the referenced S3/table input exists for this run. | `data.input_path` |
| Input records/schema | ⚪ NOT CHECKED | Data | Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence. | `data.records` |
| SQL/database path | ⚪ NOT CHECKED | Data | Review SQL, JDBC, metastore, and database-side diagnostics. | `data.sql` |
| Output path | ⚪ NOT CHECKED | Data | Check whether the output path already exists or is blocked. | `data.output_path` |
| Namespace | ⚪ INCONCLUSIVE | Kubernetes | Confirm the namespace exists and is usable by EMR on EKS. | `kubernetes.namespace` |
| Driver pod | ⚪ INCONCLUSIVE | Kubernetes | Inspect driver pod phase, container status, and termination reason. | `kubernetes.driver_pod` |
| Executor pods | ⚪ INCONCLUSIVE | Kubernetes | Inspect executor pod phase, restarts, evictions, and termination reasons. | `kubernetes.executor_pods` |
| Image pull | ⚪ INCONCLUSIVE | Kubernetes | Inspect pod waiting reasons such as ImagePullBackOff or ErrImagePull. | `kubernetes.image_pull` |
| Scheduling | ⚪ INCONCLUSIVE | Kubernetes | Inspect pending pods, unschedulable reasons, and node resource pressure. | `kubernetes.scheduling` |
| Evictions | ⚪ INCONCLUSIVE | Kubernetes | Inspect pod eviction reasons and node pressure signals. | `kubernetes.evictions` |
| Driver | ⚪ NOT CHECKED | Spark Runtime | Review Spark driver logs and driver pod evidence. | `spark.driver` |
| Executors | ⚪ NOT CHECKED | Spark Runtime | Review executor logs, lost executor events, and pod lifecycle evidence. | `spark.executors` |
| Shuffle | ⚪ NOT CHECKED | Spark Runtime | Inspect shuffle spill, fetch failure, skew, and failed stage evidence. | `spark.shuffle` |
| Memory | ⚪ NOT CHECKED | Spark Runtime | Check Spark OOM and Kubernetes OOMKilled evidence. | `spark.memory` |
| Dependencies | ⚪ NOT CHECKED | Spark Runtime | Review Python modules, JARs, images, and classpath compatibility. | `spark.dependencies` |
| S3 logs | ⚪ INCONCLUSIVE | Observability | Confirm EMR on EKS S3 monitoring logs are enabled and readable. | `observability.s3_logs` |
| CloudWatch logs | ⚪ INCONCLUSIVE | Observability | Confirm EMR on EKS CloudWatch logs are enabled and readable. | `observability.cloudwatch_logs` |
| Kubernetes access | ⚪ INCONCLUSIVE | Observability | Confirm read-only Kubernetes pod diagnostics are available. | `observability.kubernetes_access` |
| EKS/Spark metrics | ⚪ INCONCLUSIVE | Observability | Collect runtime metrics for the EMR on EKS job window when available. | `observability.metrics` |
| Pod template/resources | ⚪ NOT CHECKED | Configuration | Review pod template, requests, limits, and executor resources. | `configuration.pod_template_resources` |
| Spark configuration | ⚪ NOT CHECKED | Configuration | Review Spark memory, shuffle, retry, and AQE configuration. | `configuration.spark_config` |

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
├─ Kubernetes ⚪ INCONCLUSIVE
│  ├─ Namespace ⚪ INCONCLUSIVE
│  ├─ Driver pod ⚪ INCONCLUSIVE
│  ├─ Executor pods ⚪ INCONCLUSIVE
│  ├─ Image pull ⚪ INCONCLUSIVE
│  ├─ Scheduling ⚪ INCONCLUSIVE
│  └─ Evictions ⚪ INCONCLUSIVE
├─ Spark Runtime ⚪ NOT CHECKED
│  ├─ Driver ⚪ NOT CHECKED
│  ├─ Executors ⚪ NOT CHECKED
│  ├─ Shuffle ⚪ NOT CHECKED
│  ├─ Memory ⚪ NOT CHECKED
│  └─ Dependencies ⚪ NOT CHECKED
├─ Observability ⚪ INCONCLUSIVE
│  ├─ S3 logs ⚪ INCONCLUSIVE
│  ├─ CloudWatch logs ⚪ INCONCLUSIVE
│  ├─ Kubernetes access ⚪ INCONCLUSIVE
│  └─ EKS/Spark metrics ⚪ INCONCLUSIVE
└─ Configuration ⚪ NOT CHECKED
   ├─ Pod template/resources ⚪ NOT CHECKED
   └─ Spark configuration ⚪ NOT CHECKED
```

## 4. Checks Requiring Follow-Up

| Area | Checks Not Fully Evaluated Yet | Why Follow-Up Is Needed | What Would Confirm It |
|---|---|---|---|
| Infrastructure | Execution role / IRSA, Virtual cluster | Initial triage has not evaluated 2 checks in this area yet. | Inspect the EMR on EKS execution role, IRSA, S3, and KMS permissions. Describe the EMR Containers virtual cluster and state. |
| Data | Input path, Output path, Input records/schema, SQL/database path | Initial triage has not evaluated 4 checks in this area yet. | Verify the referenced S3/table input exists for this run. Check whether the output path already exists or is blocked. Also review 2 other checks. |
| Kubernetes | Driver pod, Evictions, Executor pods, Image pull; +2 more | Read-only Kubernetes pod diagnostics are unavailable for these checks. | Inspect driver pod phase, container status, and termination reason. Inspect pod eviction reasons and node pressure signals. Also review 4 other checks. |
| Spark Runtime | Dependencies, Driver, Executors, Memory; +1 more | Initial triage has not evaluated 5 checks in this area yet. | Review Python modules, JARs, images, and classpath compatibility. Review Spark driver logs and driver pod evidence. Also review 3 other checks. |
| Observability | CloudWatch logs, S3 logs, EKS/Spark metrics, Kubernetes access | Mixed missing evidence: KUBERNETES_ACCESS_UNAVAILABLE, LOGS_UNAVAILABLE, METRICS_UNAVAILABLE. | Confirm EMR on EKS CloudWatch logs are enabled and readable. Confirm EMR on EKS S3 monitoring logs are enabled and readable. Also review 2 other checks. |
| Configuration | Pod template/resources, Spark configuration | Initial triage has not evaluated 2 checks in this area yet. | Review pod template, requests, limits, and executor resources. Review Spark memory, shuffle, retry, and AQE configuration. |

## 5. What Harrier Will Explore Next

1. Treat this as initial triage only; use the flagged checks to choose the detailed investigation path.
2. Review NOT CHECKED items by collecting the missing logs, metrics, or runtime diagnostics.

## 6. Plain-English Readout

The initial checks have not isolated a likely failure area yet. Harrier should collect the missing evidence listed in the inconclusive checks before making a final root-cause call.
