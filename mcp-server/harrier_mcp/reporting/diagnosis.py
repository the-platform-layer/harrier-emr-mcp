from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.finding import Finding
from harrier_mcp.models.report import (
    INITIAL_TRIAGE_NOTICE,
    DiagnosisArea,
    DiagnosisAreaSummary,
    DiagnosisCheck,
    DiagnosisConfidence,
    DiagnosisReport,
    DiagnosisStatus,
    DiagnosisUnknown,
    DiagnosisUnknownReason,
    LogExcerpt,
)


MAX_LOG_EXCERPTS = 5
MAX_LOG_EXCERPT_LINES = 8
MAX_LOG_EXCERPT_LINE_CHARS = 240

FindingStatus = Literal["ISSUE", "WARN"]


@dataclass(frozen=True)
class CheckDefinition:
    check_id: str
    name: str
    area: DiagnosisArea
    confirmation_hint: str


@dataclass(frozen=True)
class FindingTarget:
    check_id: str
    status: FindingStatus = "ISSUE"


CHECK_DEFINITIONS: dict[str, tuple[CheckDefinition, ...]] = {
    "emr_ec2": (
        CheckDefinition("infra.iam", "IAM role", DiagnosisArea.INFRASTRUCTURE, "Check the EMR EC2 instance profile and step execution permissions."),
        CheckDefinition("infra.s3_access", "S3 access", DiagnosisArea.INFRASTRUCTURE, "Inspect S3 bucket and prefix permissions for the EMR role."),
        CheckDefinition("infra.kms", "KMS access", DiagnosisArea.INFRASTRUCTURE, "Verify KMS key policy and IAM permissions for encrypted inputs or outputs."),
        CheckDefinition("infra.cluster_capacity", "Cluster capacity", DiagnosisArea.INFRASTRUCTURE, "Review YARN pending containers and cluster resource availability."),
        CheckDefinition("infra.storage", "HDFS/local storage", DiagnosisArea.INFRASTRUCTURE, "Check node local disks, HDFS capacity, and shuffle spill locations."),
        CheckDefinition("infra.bootstrap", "Bootstrap actions", DiagnosisArea.INFRASTRUCTURE, "Inspect EMR bootstrap action logs and exit codes."),
        CheckDefinition("data.input_path", "Input path", DiagnosisArea.DATA, "Verify the referenced S3/table input exists for this run."),
        CheckDefinition("data.records", "Input records/schema", DiagnosisArea.DATA, "Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence."),
        CheckDefinition("data.sql", "SQL/database path", DiagnosisArea.DATA, "Review SQL, JDBC, metastore, and database-side diagnostics."),
        CheckDefinition("data.output_path", "Output path", DiagnosisArea.DATA, "Check whether the output path already exists or is blocked."),
        CheckDefinition("spark.driver", "Driver", DiagnosisArea.SPARK_RUNTIME, "Review driver logs, exit reason, and Spark application events."),
        CheckDefinition("spark.resource_manager", "ResourceManager / YARN", DiagnosisArea.SPARK_RUNTIME, "Check YARN application state, container allocation, and queue pressure."),
        CheckDefinition("spark.executors", "Executors", DiagnosisArea.SPARK_RUNTIME, "Review executor logs, lost executor events, and task retry patterns."),
        CheckDefinition("spark.shuffle", "Shuffle", DiagnosisArea.SPARK_RUNTIME, "Inspect shuffle spill, fetch failure, skew, and failed stage evidence."),
        CheckDefinition("spark.memory", "Memory", DiagnosisArea.SPARK_RUNTIME, "Check driver/executor OOM, memory overhead, and GC pressure."),
        CheckDefinition("spark.dependencies", "Dependencies", DiagnosisArea.SPARK_RUNTIME, "Review Python modules, JARs, and classpath compatibility."),
        CheckDefinition("spark.python_worker", "Python worker", DiagnosisArea.SPARK_RUNTIME, "Inspect PySpark worker and UDF exception evidence."),
        CheckDefinition("observability.logs", "Driver/executor logs", DiagnosisArea.OBSERVABILITY, "Collect driver, executor, controller, and YARN container logs."),
        CheckDefinition("observability.metrics", "CloudWatch metrics", DiagnosisArea.OBSERVABILITY, "Collect CloudWatch metrics for the failure window."),
        CheckDefinition("configuration.spark_config", "Spark configuration", DiagnosisArea.CONFIGURATION, "Review Spark memory, shuffle, retry, and AQE configuration."),
    ),
    "emr_serverless": (
        CheckDefinition("infra.execution_role", "Execution role / S3 access", DiagnosisArea.INFRASTRUCTURE, "Inspect the EMR Serverless job execution role and S3/KMS permissions."),
        CheckDefinition("infra.application", "Serverless application", DiagnosisArea.INFRASTRUCTURE, "Describe the EMR Serverless application and state details."),
        CheckDefinition("infra.job_run", "Serverless job run", DiagnosisArea.INFRASTRUCTURE, "Describe the EMR Serverless job run and attempt state."),
        CheckDefinition("data.input_path", "Input path", DiagnosisArea.DATA, "Verify the referenced S3/table input exists for this run."),
        CheckDefinition("data.records", "Input records/schema", DiagnosisArea.DATA, "Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence."),
        CheckDefinition("data.sql", "SQL/database path", DiagnosisArea.DATA, "Review SQL, JDBC, metastore, and database-side diagnostics."),
        CheckDefinition("data.output_path", "Output path", DiagnosisArea.DATA, "Check whether the output path already exists or is blocked."),
        CheckDefinition("spark.driver_worker", "Driver worker", DiagnosisArea.SPARK_RUNTIME, "Review EMR Serverless Spark driver logs and worker state."),
        CheckDefinition("spark.executor_workers", "Executor workers", DiagnosisArea.SPARK_RUNTIME, "Review executor worker logs, retries, and resource pressure."),
        CheckDefinition("spark.shuffle", "Shuffle", DiagnosisArea.SPARK_RUNTIME, "Inspect shuffle spill, fetch failure, skew, and failed stage evidence."),
        CheckDefinition("spark.memory", "Memory", DiagnosisArea.SPARK_RUNTIME, "Check driver/executor OOM and worker memory limits."),
        CheckDefinition("spark.dependencies", "Dependencies", DiagnosisArea.SPARK_RUNTIME, "Review Python modules, JARs, and classpath compatibility."),
        CheckDefinition("observability.s3_logs", "S3 logs", DiagnosisArea.OBSERVABILITY, "Confirm EMR Serverless S3 monitoring logs are enabled and readable."),
        CheckDefinition("observability.cloudwatch_logs", "CloudWatch logs", DiagnosisArea.OBSERVABILITY, "Confirm EMR Serverless CloudWatch logs are enabled and readable."),
        CheckDefinition("observability.metrics", "Serverless metrics", DiagnosisArea.OBSERVABILITY, "Collect EMR Serverless CloudWatch metrics for the failure window."),
        CheckDefinition("configuration.worker_sizing", "Worker sizing", DiagnosisArea.CONFIGURATION, "Review driver/executor worker CPU and memory sizing."),
        CheckDefinition("configuration.monitoring", "Monitoring configuration", DiagnosisArea.CONFIGURATION, "Review S3 and CloudWatch monitoring configuration."),
    ),
    "emr_eks": (
        CheckDefinition("infra.execution_role_irsa", "Execution role / IRSA", DiagnosisArea.INFRASTRUCTURE, "Inspect the EMR on EKS execution role, IRSA, S3, and KMS permissions."),
        CheckDefinition("infra.virtual_cluster", "Virtual cluster", DiagnosisArea.INFRASTRUCTURE, "Describe the EMR Containers virtual cluster and state."),
        CheckDefinition("data.input_path", "Input path", DiagnosisArea.DATA, "Verify the referenced S3/table input exists for this run."),
        CheckDefinition("data.records", "Input records/schema", DiagnosisArea.DATA, "Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence."),
        CheckDefinition("data.sql", "SQL/database path", DiagnosisArea.DATA, "Review SQL, JDBC, metastore, and database-side diagnostics."),
        CheckDefinition("data.output_path", "Output path", DiagnosisArea.DATA, "Check whether the output path already exists or is blocked."),
        CheckDefinition("kubernetes.namespace", "Namespace", DiagnosisArea.KUBERNETES, "Confirm the namespace exists and is usable by EMR on EKS."),
        CheckDefinition("kubernetes.driver_pod", "Driver pod", DiagnosisArea.KUBERNETES, "Inspect driver pod phase, container status, and termination reason."),
        CheckDefinition("kubernetes.executor_pods", "Executor pods", DiagnosisArea.KUBERNETES, "Inspect executor pod phase, restarts, evictions, and termination reasons."),
        CheckDefinition("kubernetes.image_pull", "Image pull", DiagnosisArea.KUBERNETES, "Inspect pod waiting reasons such as ImagePullBackOff or ErrImagePull."),
        CheckDefinition("kubernetes.scheduling", "Scheduling", DiagnosisArea.KUBERNETES, "Inspect pending pods, unschedulable reasons, and node resource pressure."),
        CheckDefinition("kubernetes.evictions", "Evictions", DiagnosisArea.KUBERNETES, "Inspect pod eviction reasons and node pressure signals."),
        CheckDefinition("spark.driver", "Driver", DiagnosisArea.SPARK_RUNTIME, "Review Spark driver logs and driver pod evidence."),
        CheckDefinition("spark.executors", "Executors", DiagnosisArea.SPARK_RUNTIME, "Review executor logs, lost executor events, and pod lifecycle evidence."),
        CheckDefinition("spark.shuffle", "Shuffle", DiagnosisArea.SPARK_RUNTIME, "Inspect shuffle spill, fetch failure, skew, and failed stage evidence."),
        CheckDefinition("spark.memory", "Memory", DiagnosisArea.SPARK_RUNTIME, "Check Spark OOM and Kubernetes OOMKilled evidence."),
        CheckDefinition("spark.dependencies", "Dependencies", DiagnosisArea.SPARK_RUNTIME, "Review Python modules, JARs, images, and classpath compatibility."),
        CheckDefinition("observability.s3_logs", "S3 logs", DiagnosisArea.OBSERVABILITY, "Confirm EMR on EKS S3 monitoring logs are enabled and readable."),
        CheckDefinition("observability.cloudwatch_logs", "CloudWatch logs", DiagnosisArea.OBSERVABILITY, "Confirm EMR on EKS CloudWatch logs are enabled and readable."),
        CheckDefinition("observability.kubernetes_access", "Kubernetes access", DiagnosisArea.OBSERVABILITY, "Confirm read-only Kubernetes pod diagnostics are available."),
        CheckDefinition("observability.metrics", "EKS/Spark metrics", DiagnosisArea.OBSERVABILITY, "Collect runtime metrics for the EMR on EKS job window when available."),
        CheckDefinition("configuration.pod_template_resources", "Pod template/resources", DiagnosisArea.CONFIGURATION, "Review pod template, requests, limits, and executor resources."),
        CheckDefinition("configuration.spark_config", "Spark configuration", DiagnosisArea.CONFIGURATION, "Review Spark memory, shuffle, retry, and AQE configuration."),
    ),
}


def build_diagnosis_report(
    *,
    runtime: str,
    findings: list[Finding],
    evidence: list[EvidenceItem],
    warnings: list[str],
    root_cause_category: str | None = None,
    root_cause_confidence: float | None = None,
) -> DiagnosisReport:
    definitions = CHECK_DEFINITIONS.get(runtime, CHECK_DEFINITIONS["emr_ec2"])
    checks = {
        definition.check_id: DiagnosisCheck(
            check_id=definition.check_id,
            name=definition.name,
            area=definition.area,
            confirmation_hint=definition.confirmation_hint,
        )
        for definition in definitions
    }

    _mark_observability_passes(checks, evidence, runtime)
    _apply_findings(checks, findings, runtime)
    _apply_warning_unknowns(checks, warnings, runtime)

    return DiagnosisReport(
        title="Harrier Initial Diagnosis Report",
        notice=INITIAL_TRIAGE_NOTICE,
        final_root_cause_analysis=False,
        likely_area=_likely_area(root_cause_category, runtime),
        most_suspicious_signal=_suspicious_signal(root_cause_category),
        confidence=_diagnosis_confidence(root_cause_confidence),
        area_summaries=_area_summaries(definitions, checks),
        log_excerpts=build_log_excerpts(evidence=evidence, runtime=runtime),
        inconclusive_checks=_inconclusive_checks(checks),
        next_steps=_next_steps(root_cause_category, runtime, checks),
    )


def build_log_excerpts(
    *,
    evidence: list[EvidenceItem],
    runtime: str,
    max_excerpts: int = MAX_LOG_EXCERPTS,
    max_lines: int = MAX_LOG_EXCERPT_LINES,
    max_line_chars: int = MAX_LOG_EXCERPT_LINE_CHARS,
) -> list[LogExcerpt]:
    candidates = [
        item
        for item in evidence
        if item.excerpt and _is_log_like_evidence(item)
    ]
    candidates.sort(key=_evidence_sort_key, reverse=True)

    return [
        _log_excerpt_from_evidence(
            item,
            runtime=runtime,
            max_lines=max_lines,
            max_line_chars=max_line_chars,
        )
        for item in candidates[:max_excerpts]
    ]


def _apply_findings(
    checks: dict[str, DiagnosisCheck],
    findings: list[Finding],
    runtime: str,
) -> None:
    for finding in findings:
        for target in _finding_targets(finding.category, runtime):
            _update_check(
                checks,
                target.check_id,
                DiagnosisStatus(target.status),
                summary=finding.summary,
                evidence_ids=finding.evidence_ids,
            )


def _finding_targets(category: str, runtime: str) -> tuple[FindingTarget, ...]:
    runtime_targets = _runtime_specific_targets(category, runtime)
    if runtime_targets:
        return runtime_targets

    generic = {
        "KMS_ACCESS_DENIED": (FindingTarget("infra.kms"),),
        "S3_PATH_MISSING": (FindingTarget("data.input_path"),),
        "BAD_INPUT_DATA": (FindingTarget("data.records"),),
        "OUTPUT_PATH_CONFLICT": (FindingTarget("data.output_path"),),
        "METASTORE_ERROR": (FindingTarget("data.sql"),),
        "DB_CONNECTION_FAILURE": (FindingTarget("data.sql"),),
        "DB_LOCK_TIMEOUT": (FindingTarget("data.sql"),),
        "DB_PARTITION_HOTSPOT": (FindingTarget("data.sql"),),
        "DB_LARGE_JOIN_SPILL": (FindingTarget("data.sql"),),
        "DB_BAD_SQL_PLAN": (FindingTarget("data.sql"),),
        "DB_QUERY_PERFORMANCE": (FindingTarget("data.sql"),),
        "DB_MISSING_INDEX": (FindingTarget("data.sql"),),
        "DRIVER_OOM": (FindingTarget("spark.driver"), FindingTarget("spark.memory")),
        "EXECUTOR_OOM": (FindingTarget("spark.executors"), FindingTarget("spark.memory")),
        "MEMORY_OVERHEAD": (
            FindingTarget("spark.memory"),
            FindingTarget("configuration.spark_config", "WARN"),
        ),
        "EXECUTOR_LOST": (FindingTarget("spark.executors"),),
        "DATA_SKEW": (FindingTarget("spark.shuffle"),),
        "SHUFFLE_SPILL": (FindingTarget("spark.shuffle"),),
        "DEPENDENCY_MISSING": (FindingTarget("spark.dependencies"),),
        "DEPENDENCY_VERSION_CONFLICT": (FindingTarget("spark.dependencies"),),
        "HDFS_FULL": (FindingTarget("infra.storage"),),
        "LIVY_SESSION_FAILURE": (FindingTarget("spark.driver"),),
        "BOOTSTRAP_FAILURE": (FindingTarget("infra.bootstrap"),),
        "CLUSTER_CAPACITY": (FindingTarget("infra.cluster_capacity"),),
        "PYTHON_WORKER_CRASH": (FindingTarget("spark.python_worker"),),
        "RUNNING_JOB_DATA_DELAY": (FindingTarget("spark.shuffle", "WARN"),),
        "RUNNING_JOB_RESOURCE_DELAY": (FindingTarget("infra.cluster_capacity", "WARN"),),
        "RUNNING_JOB_DB_DELAY": (FindingTarget("data.sql", "WARN"),),
    }
    return generic.get(category, ())


def _runtime_specific_targets(category: str, runtime: str) -> tuple[FindingTarget, ...]:
    if runtime == "emr_serverless":
        return {
            "S3_ACCESS_DENIED": (FindingTarget("infra.execution_role"),),
            "KMS_ACCESS_DENIED": (FindingTarget("infra.execution_role"),),
            "EXECUTOR_OOM": (
                FindingTarget("spark.executor_workers"),
                FindingTarget("spark.memory"),
                FindingTarget("configuration.worker_sizing", "WARN"),
            ),
            "DRIVER_OOM": (
                FindingTarget("spark.driver_worker"),
                FindingTarget("spark.memory"),
                FindingTarget("configuration.worker_sizing", "WARN"),
            ),
            "MEMORY_OVERHEAD": (
                FindingTarget("spark.memory"),
                FindingTarget("configuration.worker_sizing", "WARN"),
            ),
            "EXECUTOR_LOST": (FindingTarget("spark.executor_workers"),),
            "RUNNING_JOB_RESOURCE_DELAY": (FindingTarget("configuration.worker_sizing", "WARN"),),
        }.get(category, ())

    if runtime == "emr_eks":
        return {
            "S3_ACCESS_DENIED": (FindingTarget("infra.execution_role_irsa"),),
            "KMS_ACCESS_DENIED": (FindingTarget("infra.execution_role_irsa"),),
            "EKS_IMAGE_PULL_FAILURE": (FindingTarget("kubernetes.image_pull"),),
            "EKS_DRIVER_POD_FAILED": (
                FindingTarget("kubernetes.driver_pod"),
                FindingTarget("spark.driver", "WARN"),
            ),
            "EKS_EXECUTOR_POD_EVICTED": (
                FindingTarget("kubernetes.executor_pods"),
                FindingTarget("kubernetes.evictions"),
                FindingTarget("spark.executors", "WARN"),
            ),
            "EKS_POD_PENDING": (FindingTarget("kubernetes.scheduling"),),
            "EXECUTOR_OOM": (
                FindingTarget("spark.executors"),
                FindingTarget("spark.memory"),
                FindingTarget("configuration.pod_template_resources", "WARN"),
            ),
            "DRIVER_OOM": (
                FindingTarget("spark.driver"),
                FindingTarget("spark.memory"),
                FindingTarget("configuration.pod_template_resources", "WARN"),
            ),
            "MEMORY_OVERHEAD": (
                FindingTarget("spark.memory"),
                FindingTarget("configuration.pod_template_resources", "WARN"),
            ),
            "RUNNING_JOB_RESOURCE_DELAY": (
                FindingTarget("kubernetes.scheduling", "WARN"),
                FindingTarget("configuration.pod_template_resources", "WARN"),
            ),
        }.get(category, ())

    if category == "S3_ACCESS_DENIED":
        return (FindingTarget("infra.s3_access"),)
    return ()


def _mark_observability_passes(
    checks: dict[str, DiagnosisCheck],
    evidence: list[EvidenceItem],
    runtime: str,
) -> None:
    has_s3_logs = any(_is_s3_log_evidence(item) for item in evidence)
    has_cloudwatch_logs = any(_is_cloudwatch_log_evidence(item) for item in evidence)
    has_any_logs = any(_is_log_like_evidence(item) for item in evidence)
    has_metrics = any(item.source == "metrics" for item in evidence)
    has_kubernetes = any(item.source == "kubernetes" for item in evidence)

    if runtime == "emr_ec2":
        if has_any_logs:
            _update_check(
                checks,
                "observability.logs",
                DiagnosisStatus.PASS,
                summary="Harrier collected log evidence for the initial triage.",
            )
        if has_metrics:
            _update_check(
                checks,
                "observability.metrics",
                DiagnosisStatus.PASS,
                summary="Harrier collected metric evidence for the initial triage.",
            )
        return

    if has_s3_logs:
        _update_check(
            checks,
            "observability.s3_logs",
            DiagnosisStatus.PASS,
            summary="Harrier collected S3 log evidence for the initial triage.",
        )
    if has_cloudwatch_logs:
        _update_check(
            checks,
            "observability.cloudwatch_logs",
            DiagnosisStatus.PASS,
            summary="Harrier collected CloudWatch log evidence for the initial triage.",
        )
    elif has_any_logs:
        log_check = "observability.s3_logs" if runtime != "emr_ec2" else "observability.logs"
        _update_check(
            checks,
            log_check,
            DiagnosisStatus.PASS,
            summary="Harrier collected log evidence for the initial triage.",
        )
    if has_metrics:
        _update_check(
            checks,
            "observability.metrics",
            DiagnosisStatus.PASS,
            summary="Harrier collected metric evidence for the initial triage.",
        )
    if runtime == "emr_eks" and has_kubernetes:
        _update_check(
            checks,
            "observability.kubernetes_access",
            DiagnosisStatus.PASS,
            summary="Harrier collected read-only Kubernetes pod evidence.",
        )


def _apply_warning_unknowns(
    checks: dict[str, DiagnosisCheck],
    warnings: list[str],
    runtime: str,
) -> None:
    warning_text = "\n".join(warnings).lower()
    if not warning_text:
        if not any(_is_pass_or_issue(check) for check in checks.values()):
            _set_unknown_reason(
                checks,
                tuple(checks),
                DiagnosisUnknownReason.EVIDENCE_INCOMPLETE,
                "Harrier does not yet have enough evidence to evaluate this check.",
            )
        return

    if "log collection skipped" in warning_text or " logs " in warning_text or "getlogevents" in warning_text:
        log_check_ids = ("observability.logs", "observability.s3_logs", "observability.cloudwatch_logs")
        _set_unknown_reason(
            checks,
            log_check_ids,
            DiagnosisUnknownReason.LOGS_UNAVAILABLE,
            "Log evidence was unavailable, unreadable, or not configured for this investigation.",
        )

    if "metric collection" in warning_text or "missing_metric_data" in warning_text or " metrics " in warning_text:
        _set_unknown_reason(
            checks,
            ("observability.metrics",),
            DiagnosisUnknownReason.METRICS_UNAVAILABLE,
            "Metric evidence was unavailable or incomplete for this investigation.",
        )

    if runtime == "emr_eks" and (
        "kubernetes diagnostics" in warning_text
        or "kubectl" in warning_text
        or "kubernetes" in warning_text
    ):
        _set_unknown_reason(
            checks,
            (
                "observability.kubernetes_access",
                "kubernetes.namespace",
                "kubernetes.driver_pod",
                "kubernetes.executor_pods",
                "kubernetes.image_pull",
                "kubernetes.scheduling",
                "kubernetes.evictions",
            ),
            DiagnosisUnknownReason.KUBERNETES_ACCESS_UNAVAILABLE,
            "Read-only Kubernetes pod diagnostics were unavailable or incomplete.",
        )


def _set_unknown_reason(
    checks: dict[str, DiagnosisCheck],
    check_ids: tuple[str, ...],
    reason: DiagnosisUnknownReason,
    detail: str,
) -> None:
    for check_id in check_ids:
        check = checks.get(check_id)
        if check is None or check.status != DiagnosisStatus.UNKNOWN:
            continue
        checks[check_id] = check.model_copy(
            update={
                "summary": detail,
                "unknown_reason": reason,
            }
        )


def _update_check(
    checks: dict[str, DiagnosisCheck],
    check_id: str,
    status: DiagnosisStatus,
    *,
    summary: str,
    evidence_ids: list[str] | None = None,
) -> None:
    check = checks.get(check_id)
    if check is None:
        return

    if _status_rank(status) < _status_rank(check.status):
        merged_evidence_ids = [*check.evidence_ids, *(evidence_ids or [])]
        checks[check_id] = check.model_copy(
            update={"evidence_ids": _unique_strings(merged_evidence_ids)}
        )
        return

    checks[check_id] = check.model_copy(
        update={
            "status": status,
            "summary": summary,
            "evidence_ids": _unique_strings([*check.evidence_ids, *(evidence_ids or [])]),
            "unknown_reason": None,
        }
    )


def _area_summaries(
    definitions: tuple[CheckDefinition, ...],
    checks: dict[str, DiagnosisCheck],
) -> list[DiagnosisAreaSummary]:
    ordered_areas: list[DiagnosisArea] = []
    for definition in definitions:
        if definition.area not in ordered_areas:
            ordered_areas.append(definition.area)

    summaries = []
    for area in ordered_areas:
        area_checks = [
            checks[definition.check_id]
            for definition in definitions
            if definition.area == area and definition.check_id in checks
        ]
        status = _area_status(area_checks)
        summaries.append(
            DiagnosisAreaSummary(
                area=area,
                status=status,
                summary=_area_summary_text(area, status, area_checks),
                checks=area_checks,
            )
        )
    return summaries


def _area_status(checks: list[DiagnosisCheck]) -> DiagnosisStatus:
    if any(check.status == DiagnosisStatus.ISSUE for check in checks):
        return DiagnosisStatus.ISSUE
    if any(check.status == DiagnosisStatus.WARN for check in checks):
        return DiagnosisStatus.WARN
    if any(check.status == DiagnosisStatus.UNKNOWN for check in checks):
        return DiagnosisStatus.UNKNOWN
    if checks and all(check.status == DiagnosisStatus.PASS for check in checks):
        return DiagnosisStatus.PASS
    return DiagnosisStatus.NOT_CHECKED


def _area_summary_text(
    area: DiagnosisArea,
    status: DiagnosisStatus,
    checks: list[DiagnosisCheck],
) -> str:
    if status == DiagnosisStatus.ISSUE:
        failed = ", ".join(check.name for check in checks if check.status == DiagnosisStatus.ISSUE)
        return f"Initial triage found issue signals in {failed}."
    if status == DiagnosisStatus.WARN:
        warned = ", ".join(check.name for check in checks if check.status == DiagnosisStatus.WARN)
        return f"Initial triage found warning signals in {warned}."
    if status == DiagnosisStatus.PASS:
        return f"Initial triage found available evidence for {area.value} and no issue signal."
    if any(check.status == DiagnosisStatus.PASS for check in checks):
        return f"Some {area.value} checks had evidence, but other checks are still inconclusive."
    return f"Initial triage does not yet have enough evidence to evaluate {area.value}."


def _inconclusive_checks(checks: dict[str, DiagnosisCheck]) -> list[DiagnosisUnknown]:
    return [
        DiagnosisUnknown(
            check_id=check.check_id,
            area=check.area,
            reason=check.unknown_reason or DiagnosisUnknownReason.EVIDENCE_INCOMPLETE,
            detail=check.summary,
            confirmation_hint=check.confirmation_hint,
        )
        for check in checks.values()
        if check.status == DiagnosisStatus.UNKNOWN
    ]


def _next_steps(
    root_cause_category: str | None,
    runtime: str,
    checks: dict[str, DiagnosisCheck],
) -> list[str]:
    steps = [
        "Treat this as initial triage only; use the flagged checks to choose the detailed investigation path.",
    ]
    likely_area = _likely_area(root_cause_category, runtime)
    if likely_area is not None:
        steps.append(f"Deep-dive the {likely_area.value} checks that are marked ISSUE or WARN.")
    if any(check.status == DiagnosisStatus.UNKNOWN for check in checks.values()):
        steps.append("Resolve UNKNOWN checks by collecting the missing logs, metrics, or runtime diagnostics.")
    return steps


def _likely_area(root_cause_category: str | None, runtime: str) -> DiagnosisArea | None:
    targets = _finding_targets(root_cause_category or "UNKNOWN", runtime)
    for target in targets:
        definition = _definition_by_id(runtime, target.check_id)
        if definition is not None:
            return definition.area
    return None


def _definition_by_id(runtime: str, check_id: str) -> CheckDefinition | None:
    for definition in CHECK_DEFINITIONS.get(runtime, CHECK_DEFINITIONS["emr_ec2"]):
        if definition.check_id == check_id:
            return definition
    return None


def _log_excerpt_from_evidence(
    evidence: EvidenceItem,
    *,
    runtime: str,
    max_lines: int,
    max_line_chars: int,
) -> LogExcerpt:
    raw_lines = [line.rstrip() for line in (evidence.excerpt or "").splitlines()]
    raw_lines = [line for line in raw_lines if line.strip()]
    excerpt_lines = [_truncate_line(line, max_line_chars) for line in raw_lines[:max_lines]]
    omitted = max(0, len(raw_lines) - len(excerpt_lines))
    truncated = omitted > 0 or any(len(line) > max_line_chars for line in raw_lines[:max_lines])

    return LogExcerpt(
        source_type=_source_label(evidence),
        runtime=runtime,
        source_uri=evidence.source_uri,
        timestamp_start=evidence.timestamp,
        timestamp_end=evidence.timestamp,
        matched_pattern=evidence.signal,
        excerpt_lines=excerpt_lines,
        truncated=truncated,
        omitted_line_count=omitted,
        fenced_excerpt=_fenced_log_excerpt(excerpt_lines),
    )


def _is_log_like_evidence(evidence: EvidenceItem) -> bool:
    if evidence.source in {"driver_logs", "executor_logs", "controller_logs", "logs", "s3_logs"}:
        return True
    if evidence.source == "kubernetes":
        return True
    uri = evidence.source_uri or ""
    return uri.startswith("s3://") or uri.startswith("cloudwatch://")


def _is_s3_log_evidence(evidence: EvidenceItem) -> bool:
    return _is_log_like_evidence(evidence) and (evidence.source_uri or "").startswith("s3://")


def _is_cloudwatch_log_evidence(evidence: EvidenceItem) -> bool:
    return _is_log_like_evidence(evidence) and (evidence.source_uri or "").startswith("cloudwatch://")


def _source_label(evidence: EvidenceItem) -> str:
    if evidence.source == "driver_logs":
        return "driver log"
    if evidence.source == "executor_logs":
        return "executor log"
    if evidence.source == "controller_logs":
        return "controller/submitter log"
    if evidence.source == "kubernetes":
        return "EKS pod log"
    if (evidence.source_uri or "").startswith("cloudwatch://"):
        return "CloudWatch log stream"
    if (evidence.source_uri or "").startswith("s3://"):
        return "S3 log object"
    return evidence.source


def _fenced_log_excerpt(lines: list[str]) -> str:
    if not lines:
        return "```log\n```"
    return "```log\n" + "\n".join(lines) + "\n```"


def _truncate_line(line: str, max_chars: int) -> str:
    if len(line) <= max_chars:
        return line
    return f"{line[: max_chars - 16]} ... [truncated]"


def _suspicious_signal(root_cause_category: str | None) -> str | None:
    if root_cause_category in {None, "UNKNOWN"}:
        return None
    return root_cause_category


def _diagnosis_confidence(score: float | None) -> DiagnosisConfidence:
    if score is None:
        return DiagnosisConfidence.LOW
    if score >= 0.85:
        return DiagnosisConfidence.HIGH
    if score >= 0.65:
        return DiagnosisConfidence.MEDIUM_HIGH
    if score >= 0.4:
        return DiagnosisConfidence.MEDIUM
    return DiagnosisConfidence.LOW


def _evidence_sort_key(evidence: EvidenceItem) -> tuple[int, datetime]:
    severity_rank = {"low": 1, "medium": 2, "high": 3, "critical": 4}
    timestamp = evidence.timestamp or datetime.min
    return severity_rank.get(evidence.severity, 0), timestamp


def _status_rank(status: DiagnosisStatus) -> int:
    return {
        DiagnosisStatus.NOT_CHECKED: 0,
        DiagnosisStatus.UNKNOWN: 1,
        DiagnosisStatus.PASS: 2,
        DiagnosisStatus.WARN: 3,
        DiagnosisStatus.ISSUE: 4,
    }[status]


def _is_pass_or_issue(check: DiagnosisCheck) -> bool:
    return check.status in {DiagnosisStatus.PASS, DiagnosisStatus.WARN, DiagnosisStatus.ISSUE}


def _unique_strings(values: list[str]) -> list[str]:
    seen = set()
    unique = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        unique.append(value)
    return unique
