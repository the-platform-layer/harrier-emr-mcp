from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from harrier_mcp.analyzers.log_sources import LogRole, LogSource


class LogLayoutResult(BaseModel):
    sources: list[LogSource] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class EmrEc2LogLayout:
    runtime = "emr_ec2"

    def s3_cluster_prefix(self, prefix: str, cluster_id: str) -> str:
        clean_prefix = prefix.strip("/")
        if clean_prefix.endswith(cluster_id):
            return f"{clean_prefix}/"
        if clean_prefix:
            return f"{clean_prefix}/{cluster_id}/"
        return f"{cluster_id}/"

    def discover_s3_sources(
        self,
        *,
        bucket: str,
        objects: list[dict[str, Any]],
        cluster_id: str,
        prefix: str = "",
        step_id: str | None = None,
        yarn_application_id: str | None = None,
    ) -> LogLayoutResult:
        cluster_prefix = self.s3_cluster_prefix(prefix, cluster_id)
        return LogLayoutResult(
            sources=[
                _s3_source(
                    runtime=self.runtime,
                    bucket=bucket,
                    obj=obj,
                    role=_ec2_role(obj["Key"], step_id, yarn_application_id),
                    metadata={"cluster_id": cluster_id},
                )
                for obj in objects
                if obj.get("Key") and obj["Key"].startswith(cluster_prefix)
            ]
        )


class EmrServerlessLogLayout:
    runtime = "emr_serverless"

    def s3_job_prefix(
        self,
        *,
        prefix: str = "",
        serverless_application_id: str,
        job_run_id: str,
        attempt: int | None = None,
    ) -> str:
        base = _join_prefix(prefix, "applications", serverless_application_id, "jobs", job_run_id)
        if attempt is not None:
            return _join_prefix(base, "attempts", str(attempt), trailing=True)
        return _join_prefix(base, trailing=True)

    def s3_job_prefixes(
        self,
        *,
        prefix: str = "",
        serverless_application_id: str,
        job_run_id: str,
        attempt: int | None = None,
    ) -> list[str]:
        base = self.s3_job_prefix(
            prefix=prefix,
            serverless_application_id=serverless_application_id,
            job_run_id=job_run_id,
            attempt=None,
        )
        if attempt is None:
            return [base]
        attempt_prefix = self.s3_job_prefix(
            prefix=prefix,
            serverless_application_id=serverless_application_id,
            job_run_id=job_run_id,
            attempt=attempt,
        )
        return [attempt_prefix, base]

    def discover_s3_sources(
        self,
        *,
        bucket: str,
        objects: list[dict[str, Any]],
        prefix: str = "",
        serverless_application_id: str,
        job_run_id: str,
        attempt: int | None = None,
    ) -> LogLayoutResult:
        job_prefix = self.s3_job_prefix(
            prefix=prefix,
            serverless_application_id=serverless_application_id,
            job_run_id=job_run_id,
            attempt=attempt,
        )
        return LogLayoutResult(
            sources=[
                _s3_source(
                    runtime=self.runtime,
                    bucket=bucket,
                    obj=obj,
                    role=_serverless_role(obj["Key"]),
                    metadata={
                        "serverless_application_id": serverless_application_id,
                        "job_run_id": job_run_id,
                    },
                )
                for obj in objects
                if obj.get("Key") and obj["Key"].startswith(job_prefix)
            ]
        )

    def discover_cloudwatch_sources(
        self,
        *,
        log_group: str,
        log_streams: list[str],
        serverless_application_id: str,
        job_run_id: str,
        attempt: int | None = None,
        log_stream_prefix: str = "",
    ) -> LogLayoutResult:
        expected_prefixes = self.s3_job_prefixes(
            prefix=log_stream_prefix,
            serverless_application_id=serverless_application_id,
            job_run_id=job_run_id,
            attempt=attempt,
        )
        return LogLayoutResult(
            sources=[
                _cloudwatch_source(
                    runtime=self.runtime,
                    log_group=log_group,
                    log_stream=stream,
                    role=_serverless_role(stream),
                    metadata={
                        "serverless_application_id": serverless_application_id,
                        "job_run_id": job_run_id,
                    },
                )
                for stream in log_streams
                if any(stream.startswith(expected) for expected in expected_prefixes)
            ]
        )


class EmrEksLogLayout:
    runtime = "emr_eks"

    def s3_job_prefix(
        self,
        *,
        prefix: str = "",
        virtual_cluster_id: str,
        job_run_id: str,
    ) -> str:
        return _join_prefix(prefix, virtual_cluster_id, "jobs", job_run_id, "containers", trailing=True)

    def discover_s3_sources(
        self,
        *,
        bucket: str,
        objects: list[dict[str, Any]],
        prefix: str = "",
        virtual_cluster_id: str,
        job_run_id: str,
    ) -> LogLayoutResult:
        job_prefix = self.s3_job_prefix(
            prefix=prefix,
            virtual_cluster_id=virtual_cluster_id,
            job_run_id=job_run_id,
        )
        return LogLayoutResult(
            sources=[
                _s3_source(
                    runtime=self.runtime,
                    bucket=bucket,
                    obj=obj,
                    role=_eks_role(obj["Key"]),
                    metadata={
                        "virtual_cluster_id": virtual_cluster_id,
                        "job_run_id": job_run_id,
                    },
                )
                for obj in objects
                if obj.get("Key") and obj["Key"].startswith(job_prefix)
            ]
        )

    def discover_cloudwatch_sources(
        self,
        *,
        log_group: str,
        log_stream_prefix: str,
        log_streams: list[str],
    ) -> LogLayoutResult:
        clean_prefix = log_stream_prefix.strip("/")
        return LogLayoutResult(
            sources=[
                _cloudwatch_source(
                    runtime=self.runtime,
                    log_group=log_group,
                    log_stream=stream,
                    role=_eks_role(stream),
                    metadata={"log_stream_prefix": clean_prefix},
                )
                for stream in log_streams
                if stream.strip("/").startswith(clean_prefix)
            ]
        )


def _s3_source(
    *,
    runtime: str,
    bucket: str,
    obj: dict[str, Any],
    role: LogRole,
    metadata: dict[str, str],
) -> LogSource:
    key = obj["Key"]
    return LogSource(
        runtime=runtime,
        backend="s3",
        role=role,
        source_uri=f"s3://{bucket}/{key}",
        size=obj.get("Size", 0),
        last_modified=obj.get("LastModified"),
        gzip=key.endswith(".gz"),
        bucket=bucket,
        key=key,
        metadata=metadata,
    )


def _cloudwatch_source(
    *,
    runtime: str,
    log_group: str,
    log_stream: str,
    role: LogRole,
    metadata: dict[str, str] | None = None,
) -> LogSource:
    return LogSource(
        runtime=runtime,
        backend="cloudwatch",
        role=role,
        source_uri=f"cloudwatch://{log_group}/{log_stream}",
        log_group=log_group,
        log_stream=log_stream,
        metadata=metadata or {},
    )


def _ec2_role(key: str, step_id: str | None, yarn_application_id: str | None) -> LogRole:
    lower_key = key.lower()
    filename = lower_key.rsplit("/", 1)[-1]

    if step_id and f"/steps/{step_id.lower()}/" in lower_key:
        if filename.startswith("controller"):
            return "controller"
        return "step"

    if "container_" in lower_key or "/containers/" in lower_key:
        if yarn_application_id and yarn_application_id.lower() not in lower_key:
            return "unknown"
        return "executor"

    return "unknown"


def _serverless_role(path: str) -> LogRole:
    upper_path = path.upper()
    if "/SPARK_DRIVER/" in upper_path:
        return "driver"
    if "/SPARK_EXECUTOR/" in upper_path:
        return "executor"
    return "unknown"


def _eks_role(path: str) -> LogRole:
    lower_path = path.lower()
    if (
        "spark-submit" in lower_path
        or "submitter" in lower_path
        or "job-runner" in lower_path
        or "controller" in lower_path
    ):
        return "submitter"
    if "spark-driver" in lower_path or "/driver/" in lower_path or "-driver/" in lower_path:
        return "driver"
    if (
        "spark-executor" in lower_path
        or "/executor/" in lower_path
        or "-executor-" in lower_path
        or "-exec-" in lower_path
    ):
        return "executor"
    return "unknown"


def _join_prefix(*parts: str | None, trailing: bool = False) -> str:
    joined = "/".join(str(part).strip("/") for part in parts if part)
    if trailing and joined:
        return f"{joined}/"
    return joined
