from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from harrier_mcp.analyzers.cloudwatch_log_collector import CloudWatchLogCollector
from harrier_mcp.analyzers.emr_serverless_collector import (
    EmrServerlessCollector,
    ServerlessApplicationDetails,
    ServerlessCloudWatchLogging,
    ServerlessJobRunAttempt,
    ServerlessJobRunDetails,
    ServerlessMonitoringConfiguration,
)
from harrier_mcp.analyzers.emr_serverless_metrics import EmrServerlessMetricsCollector
from harrier_mcp.analyzers.s3_log_collector import parse_s3_uri
from harrier_mcp.analyzers.s3_log_source_collector import S3LogSourceCollector
from harrier_mcp.models.investigation import EmrServerlessTarget, InvestigationInput
from harrier_mcp.runtimes.base import (
    RuntimeJobMetadata,
    RuntimeLogEvidence,
    RuntimeMetricEvidence,
    timeline_events,
    warning_text,
)
from harrier_mcp.runtimes.log_layouts import EmrServerlessLogLayout


@dataclass
class EmrServerlessJobMetadata(RuntimeJobMetadata):
    application: ServerlessApplicationDetails | None = None
    job_run: ServerlessJobRunDetails | None = None
    attempts: list[ServerlessJobRunAttempt] = field(default_factory=list)
    s3_log_uri: str | None = None
    cloudwatch: ServerlessCloudWatchLogging | None = None
    serverless_application_id: str | None = None
    job_run_id: str | None = None
    attempt: int | None = None


class EmrServerlessProvider:
    runtime = "emr_serverless"

    def __init__(
        self,
        *,
        serverless_collector: EmrServerlessCollector | Any | None = None,
        s3_log_source_collector: S3LogSourceCollector | Any | None = None,
        cloudwatch_log_collector: CloudWatchLogCollector | Any | None = None,
        serverless_metric_collector: EmrServerlessMetricsCollector | Any | None = None,
        log_layout: EmrServerlessLogLayout | None = None,
    ) -> None:
        self._serverless_collector = serverless_collector or EmrServerlessCollector()
        self._s3_log_source_collector = s3_log_source_collector or S3LogSourceCollector()
        self._cloudwatch_log_collector = cloudwatch_log_collector or CloudWatchLogCollector()
        self._serverless_metric_collector = (
            serverless_metric_collector or EmrServerlessMetricsCollector()
        )
        self._layout = log_layout or EmrServerlessLogLayout()

    def collect_job_metadata(self, request: InvestigationInput) -> EmrServerlessJobMetadata:
        target = _target(request)
        metadata = EmrServerlessJobMetadata(
            runtime="emr_serverless",
            deploy_mode=request.deploy_mode,
            job_state=request.job_state,
            serverless_application_id=target.serverless_application_id,
            job_run_id=target.job_run_id,
            attempt=target.attempt,
        )

        application = self._serverless_collector.get_application(
            request.account_id,
            request.region,
            target.serverless_application_id,
        )
        metadata.application = application
        metadata.warnings.extend(
            warning_text("EMR Serverless application", warning)
            for warning in application.warnings
        )

        job_run = self._serverless_collector.get_job_run(
            request.account_id,
            request.region,
            target.serverless_application_id,
            target.job_run_id,
            attempt=target.attempt,
        )
        metadata.job_run = job_run
        metadata.warnings.extend(
            warning_text("EMR Serverless job run", warning) for warning in job_run.warnings
        )
        if metadata.job_state == "unknown":
            metadata.job_state = job_run.normalized_job_state
        if metadata.attempt is None:
            metadata.attempt = job_run.attempt

        attempts = self._serverless_collector.list_job_run_attempts(
            request.account_id,
            request.region,
            target.serverless_application_id,
            target.job_run_id,
        )
        metadata.attempts = attempts.attempts
        metadata.warnings.extend(
            warning_text("EMR Serverless job attempts", warning) for warning in attempts.warnings
        )

        metadata.s3_log_uri = _first_s3_log_uri(
            job_run.monitoring_configuration,
            application.monitoring_configuration,
        )
        metadata.cloudwatch = _first_cloudwatch_config(
            job_run.monitoring_configuration,
            application.monitoring_configuration,
        )
        return metadata

    def build_timeline(self, metadata: RuntimeJobMetadata) -> list[dict]:
        if not isinstance(metadata, EmrServerlessJobMetadata):
            return []

        timeline: list[dict] = []
        if metadata.application is not None:
            timeline.extend(
                timeline_events(
                    [
                        ("serverless_application_created", metadata.application.created_at),
                        ("serverless_application_updated", metadata.application.updated_at),
                    ],
                    "emr_serverless",
                )
            )
        if metadata.job_run is not None:
            timeline.extend(
                timeline_events(
                    [
                        ("serverless_job_created", metadata.job_run.created_at),
                        ("serverless_attempt_created", metadata.job_run.attempt_created_at),
                        ("serverless_job_started", metadata.job_run.started_at),
                        ("serverless_job_ended", metadata.job_run.ended_at),
                    ],
                    "emr_serverless",
                )
            )
        return timeline

    def collect_logs(
        self,
        request: InvestigationInput,
        metadata: RuntimeJobMetadata,
    ) -> RuntimeLogEvidence:
        if not isinstance(metadata, EmrServerlessJobMetadata):
            return RuntimeLogEvidence(deploy_mode=metadata.deploy_mode)

        evidence = []
        warnings: list[str] = []
        timestamps: list[datetime] = []

        s3_evidence, s3_warnings, s3_timestamps = self._collect_s3_logs(request, metadata)
        evidence.extend(s3_evidence)
        warnings.extend(s3_warnings)
        timestamps.extend(s3_timestamps)

        cw_evidence, cw_warnings, cw_timestamps = self._collect_cloudwatch_logs(request, metadata)
        evidence.extend(cw_evidence)
        warnings.extend(cw_warnings)
        timestamps.extend(cw_timestamps)

        if metadata.s3_log_uri is None and not _cloudwatch_enabled(metadata.cloudwatch):
            warnings.append(
                "EMR Serverless log collection skipped: no S3 or CloudWatch log configuration was available."
            )

        return RuntimeLogEvidence(
            evidence=evidence,
            warnings=warnings,
            deploy_mode=metadata.deploy_mode,
            log_timestamps=timestamps,
        )

    def collect_metrics(
        self,
        request: InvestigationInput,
        metadata: RuntimeJobMetadata,
        log_timestamps: list[datetime],
    ) -> RuntimeMetricEvidence:
        if request.time_window is None:
            return RuntimeMetricEvidence()
        if not isinstance(metadata, EmrServerlessJobMetadata):
            return RuntimeMetricEvidence()

        try:
            metric_result = self._serverless_metric_collector.collect_metrics(
                request.account_id,
                request.region,
                _application_id(metadata),
                _job_run_id(metadata),
                request.time_window,
                application_name=metadata.application.name if metadata.application else None,
                job_name=metadata.job_run.name if metadata.job_run else None,
                log_timestamps=log_timestamps,
            )
        except Exception as error:  # pragma: no cover - defensive against SDK/client errors.
            return RuntimeMetricEvidence(
                warnings=[f"EMR Serverless metric collection failed: {error}"]
            )

        return RuntimeMetricEvidence(
            evidence=metric_result.evidence,
            warnings=[
                warning_text("EMR Serverless metrics", warning)
                for warning in metric_result.warnings
            ],
        )

    def _collect_s3_logs(
        self,
        request: InvestigationInput,
        metadata: EmrServerlessJobMetadata,
    ) -> tuple[list, list[str], list[datetime]]:
        if metadata.s3_log_uri is None:
            return [], [], []

        parsed = parse_s3_uri(metadata.s3_log_uri)
        discoveries = []
        layout_result = None
        for prefix in self._layout.s3_job_prefixes(
            prefix=parsed.prefix,
            serverless_application_id=_application_id(metadata),
            job_run_id=_job_run_id(metadata),
            attempt=metadata.attempt,
        ):
            discovery = self._s3_log_source_collector.list_objects(
                bucket=parsed.bucket,
                prefix=prefix,
                region=request.region,
            )
            discoveries.append(discovery)
            candidate = self._layout.discover_s3_sources(
                bucket=parsed.bucket,
                objects=discovery.objects,
                prefix=parsed.prefix,
                serverless_application_id=_application_id(metadata),
                job_run_id=_job_run_id(metadata),
                attempt=metadata.attempt if "/attempts/" in prefix else None,
            )
            if candidate.sources or layout_result is None:
                layout_result = candidate
            if candidate.sources:
                break

        if layout_result is None:
            return [], [], []
        collection = self._s3_log_source_collector.collect_logs(
            log_sources=layout_result.sources,
            region=request.region,
        )
        warnings = [
            *(
                warning_text("EMR Serverless S3 log discovery", warning)
                for discovery in discoveries
                for warning in discovery.warnings
            ),
            *layout_result.warnings,
            *(warning_text("EMR Serverless S3 logs", warning) for warning in collection.warnings),
        ]
        timestamps = [
            source.last_modified for source in layout_result.sources if source.last_modified is not None
        ]
        return collection.evidence, warnings, timestamps

    def _collect_cloudwatch_logs(
        self,
        request: InvestigationInput,
        metadata: EmrServerlessJobMetadata,
    ) -> tuple[list, list[str], list[datetime]]:
        config = metadata.cloudwatch
        if not _cloudwatch_enabled(config) or config.log_group_name is None:
            return [], [], []

        stream_prefix = config.log_stream_name_prefix or ""
        discovery = self._cloudwatch_log_collector.discover_log_streams(
            log_group=config.log_group_name,
            log_stream_prefix=stream_prefix,
            region=request.region,
        )
        layout_result = self._layout.discover_cloudwatch_sources(
            log_group=config.log_group_name,
            log_streams=discovery.log_streams,
            serverless_application_id=_application_id(metadata),
            job_run_id=_job_run_id(metadata),
            attempt=metadata.attempt,
            log_stream_prefix=stream_prefix,
        )
        collection = self._cloudwatch_log_collector.collect_logs(
            log_sources=layout_result.sources,
            region=request.region,
            start_time=request.time_window.start if request.time_window else None,
            end_time=request.time_window.end if request.time_window else None,
        )
        warnings = [
            *(warning_text("EMR Serverless CloudWatch log discovery", warning) for warning in discovery.warnings),
            *layout_result.warnings,
            *(warning_text("EMR Serverless CloudWatch logs", warning) for warning in collection.warnings),
        ]
        timestamps = [event.timestamp for event in collection.events if event.timestamp is not None]
        return collection.evidence, warnings, timestamps


def _target(request: InvestigationInput) -> EmrServerlessTarget:
    if not isinstance(request.target, EmrServerlessTarget):
        raise ValueError("EMR Serverless provider requires an EmrServerlessTarget.")
    return request.target


def _application_id(metadata: EmrServerlessJobMetadata) -> str:
    if metadata.serverless_application_id is None:
        raise ValueError("EMR Serverless metadata is missing application id.")
    return metadata.serverless_application_id


def _job_run_id(metadata: EmrServerlessJobMetadata) -> str:
    if metadata.job_run_id is None:
        raise ValueError("EMR Serverless metadata is missing job run id.")
    return metadata.job_run_id


def _first_s3_log_uri(
    primary: ServerlessMonitoringConfiguration,
    fallback: ServerlessMonitoringConfiguration,
) -> str | None:
    if primary.s3 and primary.s3.log_uri:
        return primary.s3.log_uri
    if fallback.s3:
        return fallback.s3.log_uri
    return None


def _first_cloudwatch_config(
    primary: ServerlessMonitoringConfiguration,
    fallback: ServerlessMonitoringConfiguration,
) -> ServerlessCloudWatchLogging | None:
    if primary.cloudwatch and primary.cloudwatch.enabled:
        return primary.cloudwatch
    if fallback.cloudwatch and fallback.cloudwatch.enabled:
        return fallback.cloudwatch
    return None


def _cloudwatch_enabled(config: ServerlessCloudWatchLogging | None) -> bool:
    return config is not None and config.enabled
