"""CloudWatch metric collector for Amazon EMR clusters."""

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


EMR_NAMESPACE = "AWS/ElasticMapReduce"
EMR_METRIC_PERIOD_SECONDS = 300
DEFAULT_MAX_CORRELATED_TIMESTAMPS = 20
DEFAULT_MAX_DATAPOINTS_PER_METRIC = 288

MetricStatistic = Literal["Average", "Maximum", "Minimum"]
MetricTrend = Literal["rising", "falling", "flat", "unknown"]
MetricWarningCode = Literal[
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
class MetricSpec:
    name: str
    statistic: MetricStatistic
    unit: str
    label: str


METRIC_SPECS: tuple[MetricSpec, ...] = (
    MetricSpec(
        name="IsIdle",
        statistic="Average",
        unit="None",
        label="Cluster idle state",
    ),
    MetricSpec(
        name="AppsRunning",
        statistic="Average",
        unit="Count",
        label="YARN applications running",
    ),
    MetricSpec(
        name="AppsPending",
        statistic="Maximum",
        unit="Count",
        label="YARN applications pending",
    ),
    MetricSpec(
        name="ContainerPending",
        statistic="Maximum",
        unit="Count",
        label="YARN containers pending",
    ),
    MetricSpec(
        name="YARNMemoryAvailablePercentage",
        statistic="Minimum",
        unit="Percent",
        label="YARN memory available",
    ),
    MetricSpec(
        name="HDFSUtilization",
        statistic="Maximum",
        unit="Percent",
        label="HDFS utilization",
    ),
    MetricSpec(
        name="MRUnhealthyNodes",
        statistic="Maximum",
        unit="Count",
        label="MapReduce unhealthy nodes",
    ),
    MetricSpec(
        name="MRLostNodes",
        statistic="Maximum",
        unit="Count",
        label="MapReduce lost nodes",
    ),
    MetricSpec(
        name="TotalLoad",
        statistic="Average",
        unit="Count",
        label="Cluster total load",
    ),
)


class MetricWarning(BaseModel):
    code: MetricWarningCode
    message: str
    operation: str | None = None
    recoverable: bool = True


class MetricPoint(BaseModel):
    timestamp: datetime
    value: float
    unit: str | None = None


class MetricSummary(BaseModel):
    metric_name: str
    label: str
    statistic: MetricStatistic
    unit: str | None = None
    datapoints: list[MetricPoint] = Field(default_factory=list)
    latest: float | None = None
    minimum: float | None = None
    maximum: float | None = None
    average: float | None = None
    trend: MetricTrend = "unknown"
    missing: bool = False


class MetricDerivedFlags(BaseModel):
    cluster_idle: bool = False
    high_yarn_memory_possible: bool = False
    hdfs_pressure_possible: bool = False
    node_health_issue_possible: bool = False
    pending_containers_possible: bool = False
    running_job_resource_pressure_possible: bool = False
    running_job_data_delay_possible: bool = False


class CloudWatchMetricCollectionResult(BaseModel):
    account_id: str
    region: str
    cluster_id: str
    namespace: str = EMR_NAMESPACE
    start: datetime
    end: datetime
    period_seconds: int = EMR_METRIC_PERIOD_SECONDS
    metrics: list[MetricSummary] = Field(default_factory=list)
    flags: MetricDerivedFlags = Field(default_factory=MetricDerivedFlags)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    warnings: list[MetricWarning] = Field(default_factory=list)
    correlated_log_timestamps: list[datetime] = Field(default_factory=list)


def create_cloudwatch_client(region: str):
    return boto3.client("cloudwatch", region_name=region)


class CloudWatchMetricsCollector:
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
        cluster_id: str,
        time_window: TimeWindow,
        *,
        log_timestamps: list[datetime] | None = None,
    ) -> CloudWatchMetricCollectionResult:
        _validate_account_id(account_id)
        start = _ensure_utc(time_window.start)
        end = _ensure_utc(time_window.end)

        if end <= start:
            return CloudWatchMetricCollectionResult(
                account_id=account_id,
                region=region,
                cluster_id=cluster_id,
                start=start,
                end=end,
                warnings=[
                    MetricWarning(
                        code="INVALID_TIME_WINDOW",
                        message="CloudWatch metric collection requires end time after start time.",
                        operation="GetMetricStatistics",
                    )
                ],
            )

        client = self._client_for(region)
        warnings: list[MetricWarning] = []
        metrics = [
            self._collect_metric(client, cluster_id, start, end, spec, warnings)
            for spec in METRIC_SPECS
        ]
        flags = _derive_flags(metrics)

        return CloudWatchMetricCollectionResult(
            account_id=account_id,
            region=region,
            cluster_id=cluster_id,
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
        client: Any,
        cluster_id: str,
        start: datetime,
        end: datetime,
        spec: MetricSpec,
        warnings: list[MetricWarning],
    ) -> MetricSummary:
        operation = f"GetMetricStatistics:{spec.name}"
        try:
            response = client.get_metric_statistics(
                Namespace=EMR_NAMESPACE,
                MetricName=spec.name,
                Dimensions=[{"Name": "JobFlowId", "Value": cluster_id}],
                StartTime=start,
                EndTime=end,
                Period=EMR_METRIC_PERIOD_SECONDS,
                Statistics=[spec.statistic],
            )
        except ClientError as error:
            warnings.append(_warning_from_client_error(error, operation))
            return _missing_summary(spec)

        points = _metric_points(response.get("Datapoints", []), spec)
        if not points:
            warnings.append(
                MetricWarning(
                    code="MISSING_METRIC_DATA",
                    message=f"No datapoints returned for EMR metric {spec.name}.",
                    operation=operation,
                )
            )
            return _missing_summary(spec)

        values = [point.value for point in points]
        return MetricSummary(
            metric_name=spec.name,
            label=spec.label,
            statistic=spec.statistic,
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


def _metric_points(datapoints: list[dict[str, Any]], spec: MetricSpec) -> list[MetricPoint]:
    points = []
    for datapoint in datapoints:
        if spec.statistic not in datapoint or "Timestamp" not in datapoint:
            continue
        points.append(
            MetricPoint(
                timestamp=_ensure_utc(datapoint["Timestamp"]),
                value=float(datapoint[spec.statistic]),
                unit=datapoint.get("Unit", spec.unit),
            )
        )

    return sorted(points, key=lambda point: point.timestamp)[-DEFAULT_MAX_DATAPOINTS_PER_METRIC:]


def _missing_summary(spec: MetricSpec) -> MetricSummary:
    return MetricSummary(
        metric_name=spec.name,
        label=spec.label,
        statistic=spec.statistic,
        unit=spec.unit,
        missing=True,
    )


def _derive_flags(metrics: list[MetricSummary]) -> MetricDerivedFlags:
    by_name = {metric.metric_name: metric for metric in metrics if not metric.missing}

    is_idle = _latest(by_name, "IsIdle")
    apps_running = _maximum(by_name, "AppsRunning")
    apps_pending = _maximum(by_name, "AppsPending")
    containers_pending = _maximum(by_name, "ContainerPending")
    yarn_available = _minimum(by_name, "YARNMemoryAvailablePercentage")
    hdfs_utilization = _maximum(by_name, "HDFSUtilization")
    unhealthy_nodes = _maximum(by_name, "MRUnhealthyNodes")
    lost_nodes = _maximum(by_name, "MRLostNodes")
    total_load = _maximum(by_name, "TotalLoad")

    cluster_idle = is_idle is not None and is_idle >= 0.5
    pending_containers_possible = _positive(apps_pending) or _positive(containers_pending)
    high_yarn_memory_possible = yarn_available is not None and yarn_available <= 15
    hdfs_pressure_possible = hdfs_utilization is not None and hdfs_utilization >= 85
    node_health_issue_possible = _positive(unhealthy_nodes) or _positive(lost_nodes)
    running_job_resource_pressure_possible = (
        pending_containers_possible
        or high_yarn_memory_possible
        or hdfs_pressure_possible
        or node_health_issue_possible
    )
    job_active = (
        (is_idle is not None and is_idle < 0.5)
        or _positive(apps_running)
        or _positive(total_load)
    )
    running_job_data_delay_possible = job_active and not running_job_resource_pressure_possible

    return MetricDerivedFlags(
        cluster_idle=cluster_idle,
        high_yarn_memory_possible=high_yarn_memory_possible,
        hdfs_pressure_possible=hdfs_pressure_possible,
        node_health_issue_possible=node_health_issue_possible,
        pending_containers_possible=pending_containers_possible,
        running_job_resource_pressure_possible=running_job_resource_pressure_possible,
        running_job_data_delay_possible=running_job_data_delay_possible,
    )


def _evidence_from_flags(
    flags: MetricDerivedFlags,
    metrics: list[MetricSummary],
) -> list[EvidenceItem]:
    evidence: list[EvidenceItem] = []
    evidence_specs = [
        (
            flags.cluster_idle,
            "low",
            "Cluster reports idle state during the investigation window.",
            "IsIdle",
        ),
        (
            flags.pending_containers_possible,
            "high",
            "YARN applications or containers were pending during the investigation window.",
            "ContainerPending",
        ),
        (
            flags.high_yarn_memory_possible,
            "high",
            "YARN available memory dipped below the Harrier pressure threshold.",
            "YARNMemoryAvailablePercentage",
        ),
        (
            flags.hdfs_pressure_possible,
            "high",
            "HDFS utilization crossed the Harrier storage pressure threshold.",
            "HDFSUtilization",
        ),
        (
            flags.node_health_issue_possible,
            "high",
            "MapReduce node health metrics reported unhealthy or lost nodes.",
            "MRUnhealthyNodes",
        ),
        (
            flags.running_job_resource_pressure_possible,
            "high",
            "CloudWatch metrics indicate a possible running-job resource delay.",
            "YARNMemoryAvailablePercentage",
        ),
        (
            flags.running_job_data_delay_possible,
            "medium",
            "Cluster is active without obvious CloudWatch resource pressure.",
            "AppsRunning",
        ),
    ]

    for enabled, severity, signal, metric_name in evidence_specs:
        if not enabled:
            continue
        evidence.append(
            EvidenceItem(
                id=f"ev-cw-metric-{len(evidence) + 1:03d}",
                source="metrics",
                severity=severity,
                signal=signal,
                excerpt=_metric_excerpt(metric_name, metrics),
                redacted=True,
            )
        )

    return evidence


def _metric_excerpt(metric_name: str, metrics: list[MetricSummary]) -> str:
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


def _warning_from_client_error(error: ClientError, operation: str) -> MetricWarning:
    error_payload = error.response.get("Error", {})
    code = error_payload.get("Code", "AWS_ERROR")
    message = error_payload.get("Message", str(error))

    if code in PERMISSION_ERROR_CODES:
        return MetricWarning(
            code="PERMISSION_DENIED",
            message=message,
            operation=operation,
        )
    return MetricWarning(
        code="AWS_ERROR",
        message=f"{code}: {message}",
        operation=operation,
    )


def _trend(values: list[float]) -> MetricTrend:
    if len(values) < 2:
        return "unknown"
    delta = values[-1] - values[0]
    if abs(delta) < 0.01:
        return "flat"
    if delta > 0:
        return "rising"
    return "falling"


def _latest(metrics: dict[str, MetricSummary], metric_name: str) -> float | None:
    metric = metrics.get(metric_name)
    return metric.latest if metric else None


def _minimum(metrics: dict[str, MetricSummary], metric_name: str) -> float | None:
    metric = metrics.get(metric_name)
    return metric.minimum if metric else None


def _maximum(metrics: dict[str, MetricSummary], metric_name: str) -> float | None:
    metric = metrics.get(metric_name)
    return metric.maximum if metric else None


def _positive(value: float | None) -> bool:
    return value is not None and value > 0


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _validate_account_id(account_id: str) -> None:
    if not re.fullmatch(r"\d{12}", account_id):
        raise ValueError("account_id must be a 12 digit AWS account id")
