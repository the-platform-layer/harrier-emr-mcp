from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from harrier_mcp.analyzers.cloudwatch_log_collector import CloudWatchLogCollector
from harrier_mcp.analyzers.emr_eks_collector import (
    EksCloudWatchMonitoring,
    EksJobRunDetails,
    EksJobRunSummary,
    EksMonitoringConfiguration,
    EksVirtualClusterDetails,
    EmrEksCollector,
)
from harrier_mcp.analyzers.kubernetes_diagnostics import KubernetesDiagnosticsCollector
from harrier_mcp.analyzers.s3_log_collector import parse_s3_uri
from harrier_mcp.analyzers.s3_log_source_collector import S3LogSourceCollector
from harrier_mcp.models.investigation import EmrEksTarget, InvestigationInput
from harrier_mcp.runtimes.base import (
    RuntimeJobMetadata,
    RuntimeLogEvidence,
    RuntimeMetricEvidence,
    timeline_events,
    warning_text,
)
from harrier_mcp.runtimes.log_layouts import EmrEksLogLayout


@dataclass
class EmrEksJobMetadata(RuntimeJobMetadata):
    virtual_cluster: EksVirtualClusterDetails | None = None
    job_run: EksJobRunDetails | None = None
    related_job_runs: list[EksJobRunSummary] = field(default_factory=list)
    s3_log_uri: str | None = None
    cloudwatch: EksCloudWatchMonitoring | None = None
    virtual_cluster_id: str | None = None
    job_run_id: str | None = None
    eks_cluster_name: str | None = None
    namespace: str | None = None


class EmrEksProvider:
    runtime = "emr_eks"

    def __init__(
        self,
        *,
        eks_collector: EmrEksCollector | Any | None = None,
        s3_log_source_collector: S3LogSourceCollector | Any | None = None,
        cloudwatch_log_collector: CloudWatchLogCollector | Any | None = None,
        kubernetes_collector: KubernetesDiagnosticsCollector | Any | None = None,
        log_layout: EmrEksLogLayout | None = None,
    ) -> None:
        self._eks_collector = eks_collector or EmrEksCollector()
        self._s3_log_source_collector = s3_log_source_collector or S3LogSourceCollector()
        self._cloudwatch_log_collector = cloudwatch_log_collector or CloudWatchLogCollector()
        self._kubernetes_collector = kubernetes_collector or KubernetesDiagnosticsCollector()
        self._layout = log_layout or EmrEksLogLayout()

    def collect_job_metadata(self, request: InvestigationInput) -> EmrEksJobMetadata:
        target = _target(request)
        metadata = EmrEksJobMetadata(
            runtime="emr_eks",
            deploy_mode=request.deploy_mode,
            job_state=request.job_state,
            virtual_cluster_id=target.virtual_cluster_id,
            job_run_id=target.job_run_id,
            eks_cluster_name=target.eks_cluster_name,
            namespace=target.namespace,
        )

        virtual_cluster = self._eks_collector.describe_virtual_cluster(
            request.account_id,
            request.region,
            target.virtual_cluster_id,
        )
        metadata.virtual_cluster = virtual_cluster
        metadata.warnings.extend(
            warning_text("EMR on EKS virtual cluster", warning)
            for warning in virtual_cluster.warnings
        )
        if metadata.eks_cluster_name is None:
            metadata.eks_cluster_name = virtual_cluster.eks_cluster_id
        if metadata.namespace is None:
            metadata.namespace = virtual_cluster.namespace

        job_run = self._eks_collector.describe_job_run(
            request.account_id,
            request.region,
            target.virtual_cluster_id,
            target.job_run_id,
        )
        metadata.job_run = job_run
        metadata.warnings.extend(
            warning_text("EMR on EKS job run", warning) for warning in job_run.warnings
        )
        if metadata.job_state == "unknown":
            metadata.job_state = job_run.normalized_job_state

        related = self._eks_collector.list_job_runs(
            request.account_id,
            request.region,
            target.virtual_cluster_id,
        )
        metadata.related_job_runs = related.job_runs
        metadata.warnings.extend(
            warning_text("EMR on EKS job runs", warning) for warning in related.warnings
        )

        metadata.s3_log_uri = _first_s3_log_uri(job_run.monitoring_configuration)
        metadata.cloudwatch = _first_cloudwatch_config(job_run.monitoring_configuration)
        return metadata

    def build_timeline(self, metadata: RuntimeJobMetadata) -> list[dict]:
        if not isinstance(metadata, EmrEksJobMetadata):
            return []

        timeline: list[dict] = []
        if metadata.virtual_cluster is not None:
            timeline.extend(
                timeline_events(
                    [("eks_virtual_cluster_created", metadata.virtual_cluster.created_at)],
                    "emr_eks",
                )
            )
        if metadata.job_run is not None:
            timeline.extend(
                timeline_events(
                    [
                        ("eks_job_created", metadata.job_run.created_at),
                        ("eks_job_finished", metadata.job_run.finished_at),
                    ],
                    "emr_eks",
                )
            )
        return timeline

    def collect_logs(
        self,
        request: InvestigationInput,
        metadata: RuntimeJobMetadata,
    ) -> RuntimeLogEvidence:
        if not isinstance(metadata, EmrEksJobMetadata):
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

        k8s_evidence, k8s_warnings = self._collect_kubernetes_diagnostics(metadata)
        evidence.extend(k8s_evidence)
        warnings.extend(k8s_warnings)

        if metadata.s3_log_uri is None and metadata.cloudwatch is None:
            warnings.append(
                "EMR on EKS log collection skipped: no S3 or CloudWatch log configuration was available."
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
        if request.time_window is not None:
            return RuntimeMetricEvidence(
                warnings=["EMR on EKS metric collection is not implemented in Slice 26."]
            )
        return RuntimeMetricEvidence()

    def _collect_s3_logs(
        self,
        request: InvestigationInput,
        metadata: EmrEksJobMetadata,
    ) -> tuple[list, list[str], list[datetime]]:
        if metadata.s3_log_uri is None:
            return [], [], []

        parsed = parse_s3_uri(metadata.s3_log_uri)
        prefix = self._layout.s3_job_prefix(
            prefix=parsed.prefix,
            virtual_cluster_id=_virtual_cluster_id(metadata),
            job_run_id=_job_run_id(metadata),
        )
        discovery = self._s3_log_source_collector.list_objects(
            bucket=parsed.bucket,
            prefix=prefix,
            region=request.region,
        )
        layout_result = self._layout.discover_s3_sources(
            bucket=parsed.bucket,
            objects=discovery.objects,
            prefix=parsed.prefix,
            virtual_cluster_id=_virtual_cluster_id(metadata),
            job_run_id=_job_run_id(metadata),
        )
        collection = self._s3_log_source_collector.collect_logs(
            log_sources=layout_result.sources,
            region=request.region,
        )
        warnings = [
            *(warning_text("EMR on EKS S3 log discovery", warning) for warning in discovery.warnings),
            *layout_result.warnings,
            *(warning_text("EMR on EKS S3 logs", warning) for warning in collection.warnings),
        ]
        timestamps = [
            source.last_modified for source in layout_result.sources if source.last_modified is not None
        ]
        return collection.evidence, warnings, timestamps

    def _collect_cloudwatch_logs(
        self,
        request: InvestigationInput,
        metadata: EmrEksJobMetadata,
    ) -> tuple[list, list[str], list[datetime]]:
        config = metadata.cloudwatch
        if config is None or config.log_group_name is None:
            return [], [], []

        stream_prefix = self._layout.s3_job_prefix(
            prefix=config.log_stream_name_prefix or "",
            virtual_cluster_id=_virtual_cluster_id(metadata),
            job_run_id=_job_run_id(metadata),
        ).rstrip("/")
        discovery = self._cloudwatch_log_collector.discover_log_streams(
            log_group=config.log_group_name,
            log_stream_prefix=stream_prefix,
            region=request.region,
        )
        layout_result = self._layout.discover_cloudwatch_sources(
            log_group=config.log_group_name,
            log_stream_prefix=stream_prefix,
            log_streams=discovery.log_streams,
        )
        collection = self._cloudwatch_log_collector.collect_logs(
            log_sources=layout_result.sources,
            region=request.region,
            start_time=request.time_window.start if request.time_window else None,
            end_time=request.time_window.end if request.time_window else None,
        )
        warnings = [
            *(warning_text("EMR on EKS CloudWatch log discovery", warning) for warning in discovery.warnings),
            *layout_result.warnings,
            *(warning_text("EMR on EKS CloudWatch logs", warning) for warning in collection.warnings),
        ]
        timestamps = [event.timestamp for event in collection.events if event.timestamp is not None]
        return collection.evidence, warnings, timestamps

    def _collect_kubernetes_diagnostics(
        self,
        metadata: EmrEksJobMetadata,
    ) -> tuple[list, list[str]]:
        result = self._kubernetes_collector.inspect_pods(
            cluster_name=metadata.eks_cluster_name,
            namespace=metadata.namespace,
            virtual_cluster_id=_virtual_cluster_id(metadata),
            job_run_id=_job_run_id(metadata),
        )
        warnings = [
            warning_text("EMR on EKS Kubernetes diagnostics", warning)
            for warning in result.warnings
        ]
        return result.evidence, warnings


def _target(request: InvestigationInput) -> EmrEksTarget:
    if not isinstance(request.target, EmrEksTarget):
        raise ValueError("EMR on EKS provider requires an EmrEksTarget.")
    return request.target


def _virtual_cluster_id(metadata: EmrEksJobMetadata) -> str:
    if metadata.virtual_cluster_id is None:
        raise ValueError("EMR on EKS metadata is missing virtual cluster id.")
    return metadata.virtual_cluster_id


def _job_run_id(metadata: EmrEksJobMetadata) -> str:
    if metadata.job_run_id is None:
        raise ValueError("EMR on EKS metadata is missing job run id.")
    return metadata.job_run_id


def _first_s3_log_uri(primary: EksMonitoringConfiguration) -> str | None:
    if primary.s3 and primary.s3.log_uri:
        return primary.s3.log_uri
    return None


def _first_cloudwatch_config(
    primary: EksMonitoringConfiguration,
) -> EksCloudWatchMonitoring | None:
    if primary.cloudwatch and primary.cloudwatch.log_group_name:
        return primary.cloudwatch
    return None
