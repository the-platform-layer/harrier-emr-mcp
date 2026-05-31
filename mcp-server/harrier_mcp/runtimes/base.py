from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.investigation import (
    InvestigationInput,
    SparkDeployMode,
    SparkJobState,
    SparkRuntime,
)


@dataclass
class RuntimeJobMetadata:
    runtime: SparkRuntime
    deploy_mode: SparkDeployMode = "unknown"
    job_state: SparkJobState = "unknown"
    spark_application_id: str | None = None
    log_uri: str | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class RuntimeLogEvidence:
    evidence: list[EvidenceItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    deploy_mode: SparkDeployMode = "unknown"
    spark_application_id: str | None = None
    log_timestamps: list[datetime] = field(default_factory=list)


@dataclass
class RuntimeMetricEvidence:
    evidence: list[EvidenceItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class RuntimeCollection:
    evidence: list[EvidenceItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    timeline: list[dict] = field(default_factory=list)
    deploy_mode: SparkDeployMode = "unknown"
    job_state: SparkJobState = "unknown"


class RuntimeProvider(Protocol):
    runtime: SparkRuntime

    def collect_job_metadata(self, request: InvestigationInput) -> RuntimeJobMetadata:
        """Collect runtime job/application metadata and recoverable warnings."""

    def build_timeline(self, metadata: RuntimeJobMetadata) -> list[dict]:
        """Build normalized timeline entries from already-collected metadata."""

    def collect_logs(
        self,
        request: InvestigationInput,
        metadata: RuntimeJobMetadata,
    ) -> RuntimeLogEvidence:
        """Collect bounded log evidence for the runtime target."""

    def collect_metrics(
        self,
        request: InvestigationInput,
        metadata: RuntimeJobMetadata,
        log_timestamps: list[datetime],
    ) -> RuntimeMetricEvidence:
        """Collect bounded metric evidence for the runtime target."""


def collect_runtime_evidence(
    provider: RuntimeProvider,
    request: InvestigationInput,
) -> RuntimeCollection:
    metadata = provider.collect_job_metadata(request)
    timeline = provider.build_timeline(metadata)
    log_result = provider.collect_logs(request, metadata)
    metric_result = provider.collect_metrics(request, metadata, log_result.log_timestamps)

    deploy_mode = metadata.deploy_mode
    if deploy_mode == "unknown" and log_result.deploy_mode != "unknown":
        deploy_mode = log_result.deploy_mode

    return RuntimeCollection(
        evidence=[*log_result.evidence, *metric_result.evidence],
        warnings=[*metadata.warnings, *log_result.warnings, *metric_result.warnings],
        timeline=timeline,
        deploy_mode=deploy_mode,
        job_state=metadata.job_state,
    )


def warning_text(prefix: str, warning) -> str:
    code = getattr(warning, "code", "WARNING")
    operation = getattr(warning, "operation", None)
    message = getattr(warning, "message", str(warning))
    if operation:
        return f"{prefix} {operation} {code}: {message}"
    return f"{prefix} {code}: {message}"


def timeline_events(events: list[tuple[str, datetime | None]], source: str) -> list[dict]:
    return [
        {"event": event, "source": source, "timestamp": json_datetime(timestamp)}
        for event, timestamp in events
        if timestamp is not None
    ]


def json_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()
