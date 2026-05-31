"""CloudWatch metric collector for Amazon EMR Serverless jobs."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from statistics import mean
from typing import Any, Literal

import boto3
from botocore.exceptions import ClientError
from pydantic import BaseModel, Field

from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.investigation import TimeWindow


EMR_SERVERLESS_NAMESPACE = "AWS/EMRServerless"
EMR_SERVERLESS_METRIC_PERIOD_SECONDS = 60
DEFAULT_MAX_CORRELATED_TIMESTAMPS = 20
DEFAULT_MAX_DATAPOINTS_PER_METRIC = 720
DEFAULT_WORKER_TYPE = "SPARK_EXECUTORS"
DEFAULT_CAPACITY_ALLOCATION_TYPE = "OnDemandCapacity"
UNSPECIFIED_NAME = "[Unspecified]"

ServerlessMetricStatistic = Literal["Average", "Maximum", "Minimum", "Sum"]
ServerlessMetricTrend = Literal["rising", "falling", "flat", "unknown"]
ServerlessMetricDimensionSet = Literal["application", "application_worker", "job_worker"]
ServerlessMetricWarningCode = Literal[
    "INVALID_TIME_WINDOW",
    "PERMISSION_DENIED",
    "MISSING_METRIC_DATA",
    "AWS_ERROR",
]

PERMISSION_ERROR_CODES = {
    "AccessDenied",
    "AccessDeniedException",
    "UnauthorizedOperation",
    "UnrecognizedClientException",
    "ExpiredTokenException",
}


@dataclass(frozen=True)
class ServerlessMetricSpec:
    name: str
    statistic: ServerlessMetricStatistic
    unit: str
    label: str
    dimension_set: ServerlessMetricDimensionSet


SERVERLESS_METRIC_SPECS: tuple[ServerlessMetricSpec, ...] = (
    ServerlessMetricSpec(
        name="RunningJobs",
        statistic="Maximum",
        unit="Count",
        label="Serverless jobs running",
        dimension_set="application",
    ),
    ServerlessMetricSpec(
        name="PendingCreationWorkerCount",
        statistic="Maximum",
        unit="Count",
        label="Workers pending creation",
        dimension_set="application_worker",
    ),
    ServerlessMetricSpec(
        name="WorkerCpuAllocated",
        statistic="Sum",
        unit="Count",
        label="Worker CPU allocated",
        dimension_set="job_worker",
    ),
    ServerlessMetricSpec(
        name="WorkerCpuUsed",
        statistic="Sum",
        unit="Count",
        label="Worker CPU used",
        dimension_set="job_worker",
    ),
    ServerlessMetricSpec(
        name="WorkerMemoryAllocated",
        statistic="Sum",
        unit="Gigabytes",
        label="Worker memory allocated",
        dimension_set="job_worker",
    ),
    ServerlessMetricSpec(
        name="WorkerMemoryUsed",
        statistic="Sum",
        unit="Gigabytes",
        label="Worker memory used",
        dimension_set="job_worker",
    ),
    ServerlessMetricSpec(
        name="WorkerEphemeralStorageAllocated",
        statistic="Sum",
        unit="Gigabytes",
        label="Worker ephemeral storage allocated",
        dimension_set="job_worker",
    ),
    ServerlessMetricSpec(
        name="WorkerEphemeralStorageUsed",
        statistic="Sum",
        unit="Gigabytes",
        label="Worker ephemeral storage used",
        dimension_set="job_worker",
    ),
    ServerlessMetricSpec(
        name="WorkerStorageReadBytes",
        statistic="Sum",
        unit="Bytes",
        label="Worker storage read bytes",
        dimension_set="job_worker",
    ),
    ServerlessMetricSpec(
        name="WorkerStorageWriteBytes",
        statistic="Sum",
        unit="Bytes",
        label="Worker storage write bytes",
        dimension_set="job_worker",
    ),
)


class ServerlessMetricWarning(BaseModel):
    code: ServerlessMetricWarningCode
    message: str
    operation: str | None = None
    recoverable: bool = True


class ServerlessMetricPoint(BaseModel):
    timestamp: datetime
    value: float
    unit: str | None = None


class ServerlessMetricSummary(BaseModel):
    metric_name: str
    label: str
    statistic: ServerlessMetricStatistic
    dimensions: dict[str, str] = Field(default_factory=dict)
    unit: str | None = None
    datapoints: list[ServerlessMetricPoint] = Field(default_factory=list)
    latest: float | None = None
    minimum: float | None = None
    maximum: float | None = None
    average: float | None = None
    trend: ServerlessMetricTrend = "unknown"
    missing: bool = False


class ServerlessMetricDerivedFlags(BaseModel):
    job_active: bool = False
    worker_creation_pending_possible: bool = False
    cpu_saturation_possible: bool = False
    memory_saturation_possible: bool = False
    ephemeral_storage_pressure_possible: bool = False
    running_job_resource_pressure_possible: bool = False
    running_job_data_delay_possible: bool = False


class EmrServerlessMetricCollectionResult(BaseModel):
    account_id: str
    region: str
    application_id: str
    job_run_id: str
    application_name: str = UNSPECIFIED_NAME
    job_name: str = UNSPECIFIED_NAME
    namespace: str = EMR_SERVERLESS_NAMESPACE
    start: datetime
    end: datetime
    period_seconds: int = EMR_SERVERLESS_METRIC_PERIOD_SECONDS
    metrics: list[ServerlessMetricSummary] = Field(default_factory=list)
    flags: ServerlessMetricDerivedFlags = Field(default_factory=ServerlessMetricDerivedFlags)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    warnings: list[ServerlessMetricWarning] = Field(default_factory=list)
    correlated_log_timestamps: list[datetime] = Field(default_factory=list)


def create_cloudwatch_client(region: str):
    return boto3.client("cloudwatch", region_name=region)


class EmrServerlessMetricsCollector:
    def __init__(
        self,
        client: Any | None = None,
        client_factory: Callable[[str], Any] = create_cloudwatch_client,
    ) -> None:
        self._client = client
        self._client_factory = client_factory

    def collect_metrics(
        self,
        account_id: str,
        region: str,
        application_id: str,
        job_run_id: str,
        time_window: TimeWindow,
        *,
        application_name: str | None = None,
        job_name: str | None = None,
        log_timestamps: list[datetime] | None = None,
        worker_type: str = DEFAULT_WORKER_TYPE,
        capacity_allocation_type: str = DEFAULT_CAPACITY_ALLOCATION_TYPE,
    ) -> EmrServerlessMetricCollectionResult:
        _validate_account_id(account_id)
        start = _ensure_utc(time_window.start)
        end = _ensure_utc(time_window.end)
        published_application_name = _published_name(application_name)
        published_job_name = _published_name(job_name)

        if end <= start:
            return EmrServerlessMetricCollectionResult(
                account_id=account_id,
                region=region,
                application_id=application_id,
                job_run_id=job_run_id,
                application_name=published_application_name,
                job_name=published_job_name,
                start=start,
                end=end,
                warnings=[
                    ServerlessMetricWarning(
                        code="INVALID_TIME_WINDOW",
                        message="EMR Serverless metric collection requires end time after start time.",
                        operation="GetMetricStatistics",
                    )
                ],
            )

        client = self._client_for(region)
        warnings: list[ServerlessMetricWarning] = []
        metrics = [
            self._collect_metric(
                client=client,
                application_id=application_id,
                job_run_id=job_run_id,
                application_name=published_application_name,
                job_name=published_job_name,
                worker_type=worker_type,
                capacity_allocation_type=capacity_allocation_type,
                start=start,
                end=end,
                spec=spec,
                warnings=warnings,
            )
            for spec in SERVERLESS_METRIC_SPECS
        ]
        flags = _derive_flags(metrics)

        return EmrServerlessMetricCollectionResult(
            account_id=account_id,
            region=region,
            application_id=application_id,
            job_run_id=job_run_id,
            application_name=published_application_name,
            job_name=published_job_name,
            start=start,
            end=end,
            metrics=metrics,
            flags=flags,
            evidence=_evidence_from_flags(flags, metrics),
            warnings=warnings,
            correlated_log_timestamps=_correlate_timestamps(
                start,
                end,
                log_timestamps or [],
            ),
        )

    def _collect_metric(
        self,
        *,
        client: Any,
        application_id: str,
        job_run_id: str,
        application_name: str,
        job_name: str,
        worker_type: str,
        capacity_allocation_type: str,
        start: datetime,
        end: datetime,
        spec: ServerlessMetricSpec,
        warnings: list[ServerlessMetricWarning],
    ) -> ServerlessMetricSummary:
        operation = f"GetMetricStatistics:{spec.name}"
        dimensions = _dimensions(
            spec,
            application_id=application_id,
            job_run_id=job_run_id,
            application_name=application_name,
            job_name=job_name,
            worker_type=worker_type,
            capacity_allocation_type=capacity_allocation_type,
        )
        try:
            response = client.get_metric_statistics(
                Namespace=EMR_SERVERLESS_NAMESPACE,
                MetricName=spec.name,
                Dimensions=[{"Name": name, "Value": value} for name, value in dimensions.items()],
                StartTime=start,
                EndTime=end,
                Period=EMR_SERVERLESS_METRIC_PERIOD_SECONDS,
                Statistics=[spec.statistic],
            )
        except ClientError as error:
            warnings.append(_warning_from_client_error(error, operation))
            return _missing_summary(spec, dimensions)

        points = _metric_points(response.get("Datapoints", []), spec)
        if not points:
            warnings.append(
                ServerlessMetricWarning(
                    code="MISSING_METRIC_DATA",
                    message=f"No datapoints returned for EMR Serverless metric {spec.name}.",
                    operation=operation,
                )
            )
            return _missing_summary(spec, dimensions)

        values = [point.value for point in points]
        return ServerlessMetricSummary(
            metric_name=spec.name,
            label=spec.label,
            statistic=spec.statistic,
            dimensions=dimensions,
            unit=points[-1].unit or spec.unit,
            datapoints=points,
            latest=values[-1],
            minimum=min(values),
            maximum=max(values),
            average=round(mean(values), 2),
            trend=_trend(values),
            missing=False,
        )

    def _client_for(self, region: str) -> Any:
        return self._client or self._client_factory(region)


def _dimensions(
    spec: ServerlessMetricSpec,
    *,
    application_id: str,
    job_run_id: str,
    application_name: str,
    job_name: str,
    worker_type: str,
    capacity_allocation_type: str,
) -> dict[str, str]:
    dimensions = {
        "ApplicationId": application_id,
        "ApplicationName": application_name,
    }
    if spec.dimension_set == "job_worker":
        dimensions = {
            "JobId": job_run_id,
            "JobName": job_name,
            **dimensions,
        }
    if spec.dimension_set in {"application_worker", "job_worker"}:
        dimensions["WorkerType"] = worker_type
        dimensions["CapacityAllocationType"] = capacity_allocation_type
    return dimensions


def _metric_points(
    datapoints: list[dict[str, Any]],
    spec: ServerlessMetricSpec,
) -> list[ServerlessMetricPoint]:
    points = []
    for datapoint in datapoints:
        if spec.statistic not in datapoint or "Timestamp" not in datapoint:
            continue
        points.append(
            ServerlessMetricPoint(
                timestamp=_ensure_utc(datapoint["Timestamp"]),
                value=float(datapoint[spec.statistic]),
                unit=datapoint.get("Unit", spec.unit),
            )
        )

    return sorted(points, key=lambda point: point.timestamp)[
        -DEFAULT_MAX_DATAPOINTS_PER_METRIC:
    ]


def _missing_summary(
    spec: ServerlessMetricSpec,
    dimensions: dict[str, str],
) -> ServerlessMetricSummary:
    return ServerlessMetricSummary(
        metric_name=spec.name,
        label=spec.label,
        statistic=spec.statistic,
        dimensions=dimensions,
        unit=spec.unit,
        missing=True,
    )


def _derive_flags(metrics: list[ServerlessMetricSummary]) -> ServerlessMetricDerivedFlags:
    by_name = {metric.metric_name: metric for metric in metrics if not metric.missing}

    running_jobs = _maximum(by_name, "RunningJobs")
    pending_workers = _maximum(by_name, "PendingCreationWorkerCount")
    cpu_allocated = _maximum(by_name, "WorkerCpuAllocated")
    cpu_used = _maximum(by_name, "WorkerCpuUsed")
    memory_allocated = _maximum(by_name, "WorkerMemoryAllocated")
    memory_used = _maximum(by_name, "WorkerMemoryUsed")
    storage_allocated = _maximum(by_name, "WorkerEphemeralStorageAllocated")
    storage_used = _maximum(by_name, "WorkerEphemeralStorageUsed")
    storage_read = _maximum(by_name, "WorkerStorageReadBytes")
    storage_write = _maximum(by_name, "WorkerStorageWriteBytes")

    worker_creation_pending_possible = _positive(pending_workers)
    cpu_saturation_possible = _ratio_at_least(cpu_used, cpu_allocated, 0.9)
    memory_saturation_possible = _ratio_at_least(memory_used, memory_allocated, 0.9)
    ephemeral_storage_pressure_possible = _ratio_at_least(
        storage_used,
        storage_allocated,
        0.85,
    )
    running_job_resource_pressure_possible = (
        worker_creation_pending_possible
        or cpu_saturation_possible
        or memory_saturation_possible
        or ephemeral_storage_pressure_possible
    )
    job_active = (
        _positive(running_jobs)
        or _positive(cpu_used)
        or _positive(storage_read)
        or _positive(storage_write)
    )
    running_job_data_delay_possible = job_active and not running_job_resource_pressure_possible

    return ServerlessMetricDerivedFlags(
        job_active=job_active,
        worker_creation_pending_possible=worker_creation_pending_possible,
        cpu_saturation_possible=cpu_saturation_possible,
        memory_saturation_possible=memory_saturation_possible,
        ephemeral_storage_pressure_possible=ephemeral_storage_pressure_possible,
        running_job_resource_pressure_possible=running_job_resource_pressure_possible,
        running_job_data_delay_possible=running_job_data_delay_possible,
    )


def _evidence_from_flags(
    flags: ServerlessMetricDerivedFlags,
    metrics: list[ServerlessMetricSummary],
) -> list[EvidenceItem]:
    evidence: list[EvidenceItem] = []
    evidence_specs = [
        (
            flags.worker_creation_pending_possible,
            "high",
            "EMR Serverless metrics indicate a possible running job resource delay: workers were pending creation.",
            "PendingCreationWorkerCount",
        ),
        (
            flags.cpu_saturation_possible,
            "high",
            "EMR Serverless metrics indicate a possible running job resource delay: executor CPU use is near allocated capacity.",
            "WorkerCpuUsed",
        ),
        (
            flags.memory_saturation_possible,
            "high",
            "EMR Serverless metrics indicate a possible running job resource delay: executor memory use is near allocated capacity.",
            "WorkerMemoryUsed",
        ),
        (
            flags.ephemeral_storage_pressure_possible,
            "high",
            "EMR Serverless metrics indicate a possible running job resource delay: ephemeral storage use is near allocated capacity.",
            "WorkerEphemeralStorageUsed",
        ),
        (
            flags.running_job_data_delay_possible,
            "medium",
            "EMR Serverless metrics indicate a possible running job data delay: job is active without obvious CloudWatch resource pressure.",
            "WorkerStorageReadBytes",
        ),
    ]

    for enabled, severity, signal, metric_name in evidence_specs:
        if not enabled:
            continue
        evidence.append(
            EvidenceItem(
                id=f"ev-serverless-metric-{len(evidence) + 1:03d}",
                source="metrics",
                source_uri=f"cloudwatch://{EMR_SERVERLESS_NAMESPACE}/{metric_name}",
                severity=severity,
                signal=signal,
                excerpt=_metric_excerpt(metric_name, metrics),
                redacted=True,
            )
        )

    return evidence


def _metric_excerpt(metric_name: str, metrics: list[ServerlessMetricSummary]) -> str:
    metric = next((item for item in metrics if item.metric_name == metric_name), None)
    if metric is None or metric.missing:
        return f"{metric_name}: no datapoints available."
    return (
        f"{metric.metric_name} {metric.statistic}: latest={_format_value(metric.latest)}, "
        f"min={_format_value(metric.minimum)}, max={_format_value(metric.maximum)}, "
        f"avg={_format_value(metric.average)}, trend={metric.trend}"
    )


def _format_value(value: float | None) -> str:
    if value is None:
        return "unknown"
    return f"{value:.2f}"


def _correlate_timestamps(
    start: datetime,
    end: datetime,
    log_timestamps: list[datetime],
) -> list[datetime]:
    correlated = [
        timestamp
        for timestamp in (_ensure_utc(item) for item in log_timestamps)
        if start <= timestamp <= end
    ]
    return sorted(correlated)[:DEFAULT_MAX_CORRELATED_TIMESTAMPS]


def _warning_from_client_error(error: ClientError, operation: str) -> ServerlessMetricWarning:
    error_payload = error.response.get("Error", {})
    code = error_payload.get("Code", "AWS_ERROR")
    message = error_payload.get("Message", str(error))

    if code in PERMISSION_ERROR_CODES:
        return ServerlessMetricWarning(
            code="PERMISSION_DENIED",
            message=message,
            operation=operation,
        )
    return ServerlessMetricWarning(
        code="AWS_ERROR",
        message=f"{code}: {message}",
        operation=operation,
    )


def _published_name(value: str | None) -> str:
    if not value or not value.isascii():
        return UNSPECIFIED_NAME
    return value


def _trend(values: list[float]) -> ServerlessMetricTrend:
    if len(values) < 2:
        return "unknown"
    delta = values[-1] - values[0]
    if abs(delta) < 0.01:
        return "flat"
    if delta > 0:
        return "rising"
    return "falling"


def _maximum(metrics: dict[str, ServerlessMetricSummary], metric_name: str) -> float | None:
    metric = metrics.get(metric_name)
    return metric.maximum if metric else None


def _positive(value: float | None) -> bool:
    return value is not None and value > 0


def _ratio_at_least(
    numerator: float | None,
    denominator: float | None,
    threshold: float,
) -> bool:
    return denominator is not None and denominator > 0 and numerator is not None and (
        numerator / denominator
    ) >= threshold


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _validate_account_id(account_id: str) -> None:
    if not re.fullmatch(r"\d{12}", account_id):
        raise ValueError("account_id must be a 12 digit AWS account id")
