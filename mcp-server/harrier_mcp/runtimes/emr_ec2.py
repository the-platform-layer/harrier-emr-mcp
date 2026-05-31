from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from harrier_mcp.analyzers.cloudwatch_metrics import CloudWatchMetricsCollector
from harrier_mcp.analyzers.emr_collector import ClusterDetails, EMRCollector, StepDetails
from harrier_mcp.analyzers.s3_log_collector import S3LogCollector
from harrier_mcp.models.investigation import InvestigationInput
from harrier_mcp.runtimes.base import (
    RuntimeJobMetadata,
    RuntimeLogEvidence,
    RuntimeMetricEvidence,
    timeline_events,
    warning_text,
)


@dataclass
class EmrEc2JobMetadata(RuntimeJobMetadata):
    cluster_details: ClusterDetails | None = None
    step_details: StepDetails | None = None


class EmrEc2Provider:
    runtime = "emr_ec2"

    def __init__(
        self,
        *,
        emr_collector: EMRCollector | Any | None = None,
        s3_log_collector: S3LogCollector | Any | None = None,
        cloudwatch_collector: CloudWatchMetricsCollector | Any | None = None,
    ) -> None:
        self._emr_collector = emr_collector or EMRCollector()
        self._s3_log_collector = s3_log_collector or S3LogCollector()
        self._cloudwatch_collector = cloudwatch_collector or CloudWatchMetricsCollector()

    def collect_job_metadata(self, request: InvestigationInput) -> EmrEc2JobMetadata:
        cluster_id = _cluster_id(request)
        metadata = EmrEc2JobMetadata(
            runtime="emr_ec2",
            deploy_mode=request.deploy_mode,
            job_state=request.job_state,
            spark_application_id=request.yarn_application_id,
        )

        try:
            cluster_details = self._emr_collector.get_cluster_details(
                request.account_id,
                request.region,
                cluster_id,
            )
            metadata.cluster_details = cluster_details
            metadata.log_uri = cluster_details.log_uri
            metadata.warnings.extend(
                warning_text("EMR cluster", warning) for warning in cluster_details.warnings
            )
        except Exception as error:  # pragma: no cover - defensive against SDK/client errors.
            metadata.warnings.append(f"EMR cluster collection failed: {error}")

        try:
            step_details = self._emr_collector.get_step_details(
                request.account_id,
                request.region,
                cluster_id,
                request.step_id,
            )
            metadata.step_details = step_details
            metadata.warnings.extend(
                warning_text("EMR step", warning) for warning in step_details.warnings
            )
            if metadata.deploy_mode == "unknown":
                metadata.deploy_mode = step_details.inferred_deploy_mode
            if metadata.job_state == "unknown":
                metadata.job_state = step_details.job_state
            if metadata.spark_application_id is None:
                metadata.spark_application_id = step_details.application_id
        except Exception as error:  # pragma: no cover - defensive against SDK/client errors.
            metadata.warnings.append(f"EMR step collection failed: {error}")

        return metadata

    def build_timeline(self, metadata: RuntimeJobMetadata) -> list[dict]:
        if not isinstance(metadata, EmrEc2JobMetadata):
            return []

        timeline: list[dict] = []
        if metadata.cluster_details is not None:
            timeline.extend(_cluster_timeline(metadata.cluster_details))
        if metadata.step_details is not None:
            timeline.extend(_step_timeline(metadata.step_details))
        return timeline

    def collect_logs(
        self,
        request: InvestigationInput,
        metadata: RuntimeJobMetadata,
    ) -> RuntimeLogEvidence:
        cluster_id = _cluster_id(request)
        if not metadata.log_uri:
            return RuntimeLogEvidence(
                deploy_mode=metadata.deploy_mode,
                spark_application_id=metadata.spark_application_id,
                warnings=[
                    "S3 log collection skipped: EMR cluster metadata did not include a log URI."
                ],
            )

        try:
            log_result = self._s3_log_collector.collect_logs(
                log_uri=metadata.log_uri,
                cluster_id=cluster_id,
                region=request.region,
                step_id=request.step_id,
                application_id=metadata.spark_application_id,
                deploy_mode=metadata.deploy_mode,
            )
        except Exception as error:  # pragma: no cover - defensive against SDK/client errors.
            return RuntimeLogEvidence(
                deploy_mode=metadata.deploy_mode,
                spark_application_id=metadata.spark_application_id,
                warnings=[f"S3 log collection failed: {error}"],
            )

        deploy_mode = metadata.deploy_mode
        if deploy_mode == "unknown":
            deploy_mode = log_result.inferred_deploy_mode

        return RuntimeLogEvidence(
            evidence=log_result.evidence,
            warnings=[warning_text("S3 logs", warning) for warning in log_result.warnings],
            deploy_mode=deploy_mode,
            spark_application_id=log_result.application_id,
            log_timestamps=[
                log.last_modified for log in log_result.discovered_logs if log.last_modified is not None
            ],
        )

    def collect_metrics(
        self,
        request: InvestigationInput,
        metadata: RuntimeJobMetadata,
        log_timestamps: list[datetime],
    ) -> RuntimeMetricEvidence:
        if request.time_window is None:
            return RuntimeMetricEvidence(
                warnings=["CloudWatch metric collection skipped: no time_window was provided."]
            )

        try:
            metric_result = self._cloudwatch_collector.collect_metrics(
                request.account_id,
                request.region,
                _cluster_id(request),
                request.time_window,
                log_timestamps=log_timestamps,
            )
        except Exception as error:  # pragma: no cover - defensive against SDK/client errors.
            return RuntimeMetricEvidence(warnings=[f"CloudWatch metric collection failed: {error}"])

        return RuntimeMetricEvidence(
            evidence=metric_result.evidence,
            warnings=[
                warning_text("CloudWatch metrics", warning) for warning in metric_result.warnings
            ],
        )


def _cluster_id(request: InvestigationInput) -> str:
    if request.cluster_id is None:
        raise ValueError("EMR on EC2 investigations require cluster_id.")
    return request.cluster_id


def _cluster_timeline(cluster_details: ClusterDetails) -> list[dict]:
    status = cluster_details.status
    return timeline_events(
        [
            ("cluster_created", status.timeline.creation),
            ("cluster_ready", status.timeline.ready),
            ("cluster_started", status.timeline.start),
            ("cluster_ended", status.timeline.end),
        ],
        "emr",
    )


def _step_timeline(step_details: StepDetails) -> list[dict]:
    status = step_details.status
    return timeline_events(
        [
            ("step_created", status.timeline.creation),
            ("step_started", status.timeline.start),
            ("step_ended", status.timeline.end),
        ],
        "emr",
    )
