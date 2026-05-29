"""Bounded S3 log collector for archived EMR logs."""

from __future__ import annotations

import gzip
import re
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

import boto3
from botocore.exceptions import ClientError
from pydantic import BaseModel, Field

from harrier_mcp.models.evidence import EvidenceItem, EvidenceSeverity
from harrier_mcp.models.investigation import SparkDeployMode
from harrier_mcp.safety.prompt_injection import is_suspicious_evidence_text
from harrier_mcp.safety.redaction import redact


DEFAULT_MAX_BYTES_PER_LOG = 64 * 1024
DEFAULT_MAX_LOGS_TO_READ = 20
DEFAULT_EXCERPT_CHARS = 900

LogRole = Literal["step", "controller", "driver", "executor", "container", "unknown"]
WarningCode = Literal[
    "INVALID_LOG_URI",
    "PERMISSION_DENIED",
    "NOT_FOUND",
    "AWS_ERROR",
    "NO_LOGS_FOUND",
    "DEPLOY_MODE_UNKNOWN",
    "DEPLOY_MODE_AMBIGUOUS",
    "LOG_READ_FAILED",
    "PROMPT_INJECTION_DETECTED",
]

PERMISSION_ERROR_CODES = {
    "AccessDenied",
    "AccessDeniedException",
    "UnauthorizedOperation",
    "UnrecognizedClientException",
    "ExpiredTokenException",
}
NOT_FOUND_ERROR_CODES = {"NoSuchBucket", "NoSuchKey", "NotFound", "404"}
APPLICATION_ID_RE = re.compile(r"application_\d+_\d+")


@dataclass(frozen=True)
class PatternRule:
    name: str
    regex: re.Pattern[str]
    signal: str
    severity: EvidenceSeverity


PATTERN_RULES = [
    PatternRule(
        name="executor_oom",
        regex=re.compile(r"(?i)(outofmemoryerror|container killed by yarn for exceeding memory|java heap space)"),
        signal="Log contains an out-of-memory or YARN memory kill signal.",
        severity="critical",
    ),
    PatternRule(
        name="s3_access_denied",
        regex=re.compile(r"(?i)(accessdenied|access denied|403 forbidden)"),
        signal="Log contains an S3 or AWS access denied signal.",
        severity="high",
    ),
    PatternRule(
        name="s3_path_missing",
        regex=re.compile(
            r"(?i)(nosuchkey|no such key|path_not_found|"
            r"path does not exist|input path does not exist)"
        ),
        signal="Log contains an S3 path missing or object-not-found signal.",
        severity="medium",
    ),
    PatternRule(
        name="kms_access_denied",
        regex=re.compile(r"(?i)(kms.*access.?denied|access.?denied.*kms|kms:decrypt)"),
        signal="Log contains a KMS access denied signal.",
        severity="high",
    ),
    PatternRule(
        name="missing_dependency",
        regex=re.compile(r"(?i)(modulenotfounderror|classnotfoundexception|nosuchmethoderror|noclassdeffounderror)"),
        signal="Log contains a missing or incompatible dependency signal.",
        severity="high",
    ),
    PatternRule(
        name="bad_input_data",
        regex=re.compile(r"(?i)(malformed|corrupt|cannot parse|schema mismatch|bad record)"),
        signal="Log contains a malformed input or schema mismatch signal.",
        severity="medium",
    ),
    PatternRule(
        name="data_skew",
        regex=re.compile(r"(?i)(data skew|skew ratio|hot partition|long.?tail task|straggler task)"),
        signal="Log contains a data skew or long-tail task signal.",
        severity="high",
    ),
    PatternRule(
        name="shuffle_spill",
        regex=re.compile(r"(?i)(shuffle spill|memory bytes spilled|disk bytes spilled)"),
        signal="Log contains a shuffle spill signal.",
        severity="medium",
    ),
    PatternRule(
        name="executor_lost",
        regex=re.compile(r"(?i)(executor lost|lost executor|container.*exited|container.*killed)"),
        signal="Log contains executor loss or container exit evidence.",
        severity="high",
    ),
    PatternRule(
        name="python_worker_crash",
        regex=re.compile(
            r"(?i)(python worker.{0,80}(exited|crashed|died)|"
            r"an exception was thrown from the python worker|"
            r"pythonexception|python udf.{0,80}(failed|error|exception))"
        ),
        signal="Log contains a Python worker crash or unhandled UDF exception.",
        severity="high",
    ),
    PatternRule(
        name="output_path_conflict",
        regex=re.compile(
            r"(?i)(path.{0,120}already exists|already exists.{0,120}path|"
            r"analysisexception.{0,80}already exists|\[path_already_exists\])"
        ),
        signal="Log contains an output path conflict (path already exists).",
        severity="medium",
    ),
    PatternRule(
        name="hdfs_full",
        regex=re.compile(r"(?i)(no space left on device|disk.?full|hdfs.*space)"),
        signal="Log contains local disk or HDFS capacity pressure.",
        severity="high",
    ),
    PatternRule(
        name="db_issue",
        regex=re.compile(
            r"(?i)(psqlexception|jdbc|deadlock|lock timeout|connection refused|too many connections|"
            r"bad sql plan|sequential scan|seq scan|nested loop|bad join order|explain.*json|"
            r"stale statistics|missing index|large join|join spill|hash join spill|work_mem)"
        ),
        signal="Log contains JDBC or database error evidence.",
        severity="high",
    ),
    PatternRule(
        name="livy_session_failure",
        regex=re.compile(r"(?i)(livy).{0,160}(session.*failed|session.*dead|session.*error|batch.*failed|spark batch)"),
        signal="Log contains Livy session failure evidence.",
        severity="high",
    ),
    PatternRule(
        name="metastore_error",
        regex=re.compile(
            r"(?i)(table or view not found|\[table_or_view_not_found\]|"
            r"nosuchTableException|nosuchDatabaseException|"
            r"entitynotfoundexception.{0,80}(table|database)|"
            r"glue.{0,80}metastore|table.{0,40}not found in (database|catalog|glue))"
        ),
        signal="Log contains a Glue Data Catalog or Hive metastore table-not-found signal.",
        severity="medium",
    ),
]


class S3LogWarning(BaseModel):
    code: WarningCode
    message: str
    operation: str | None = None
    recoverable: bool = True


class S3LogUri(BaseModel):
    bucket: str
    prefix: str = ""


class LogObjectSummary(BaseModel):
    key: str
    size: int = 0
    last_modified: datetime | None = None
    role: LogRole = "unknown"
    source_uri: str
    gzip: bool = False


class S3LogCollectionResult(BaseModel):
    bucket: str
    prefix: str
    cluster_prefix: str
    cluster_id: str
    step_id: str | None = None
    application_id: str | None = None
    requested_deploy_mode: SparkDeployMode = "unknown"
    inferred_deploy_mode: SparkDeployMode = "unknown"
    driver_log_layout: Literal["client_step", "cluster_yarn", "unknown"] = "unknown"
    discovered_logs: list[LogObjectSummary] = Field(default_factory=list)
    step_logs: list[LogObjectSummary] = Field(default_factory=list)
    controller_logs: list[LogObjectSummary] = Field(default_factory=list)
    driver_logs: list[LogObjectSummary] = Field(default_factory=list)
    executor_logs: list[LogObjectSummary] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    warnings: list[S3LogWarning] = Field(default_factory=list)
    max_bytes_per_log: int = DEFAULT_MAX_BYTES_PER_LOG


def create_s3_client(region: str | None = None):
    return boto3.client("s3", region_name=region)


def parse_s3_uri(uri: str) -> S3LogUri:
    # Normalize legacy Hadoop schemes (s3n://, s3a://) to s3://
    for legacy in ("s3n://", "s3a://"):
        if uri.startswith(legacy):
            uri = "s3://" + uri[len(legacy):]
            break
    if not uri.startswith("s3://"):
        raise ValueError("log_uri must start with s3://")
    without_scheme = uri.removeprefix("s3://")
    bucket, separator, prefix = without_scheme.partition("/")
    if not bucket:
        raise ValueError("log_uri must include an S3 bucket")
    return S3LogUri(bucket=bucket, prefix=prefix.strip("/"))


class S3LogCollector:
    def __init__(
        self,
        client: Any | None = None,
        client_factory: Callable[[str | None], Any] = create_s3_client,
    ) -> None:
        self._client = client
        self._client_factory = client_factory

    def collect_logs(
        self,
        *,
        log_uri: str,
        cluster_id: str,
        region: str | None = None,
        step_id: str | None = None,
        application_id: str | None = None,
        deploy_mode: SparkDeployMode = "unknown",
        max_bytes_per_log: int = DEFAULT_MAX_BYTES_PER_LOG,
        max_logs_to_read: int = DEFAULT_MAX_LOGS_TO_READ,
    ) -> S3LogCollectionResult:
        try:
            parsed = parse_s3_uri(log_uri)
        except ValueError as error:
            return S3LogCollectionResult(
                bucket="",
                prefix="",
                cluster_prefix="",
                cluster_id=cluster_id,
                step_id=step_id,
                application_id=application_id,
                requested_deploy_mode=deploy_mode,
                warnings=[
                    S3LogWarning(
                        code="INVALID_LOG_URI",
                        message=str(error),
                        operation="ParseS3Uri",
                    )
                ],
                max_bytes_per_log=max_bytes_per_log,
            )

        cluster_prefix = _cluster_prefix(parsed.prefix, cluster_id)
        warnings: list[S3LogWarning] = []
        client = self._client_for(region)
        objects = self._list_objects(client, parsed.bucket, cluster_prefix, warnings)
        summaries = [
            _log_object_summary(parsed.bucket, obj, step_id, application_id)
            for obj in objects
            if obj.get("Key")
        ]

        step_logs = [item for item in summaries if item.role == "step"]
        controller_logs = [item for item in summaries if item.role == "controller"]
        effective_application_id = application_id
        if effective_application_id is None and deploy_mode != "client":
            effective_application_id = self._infer_application_id_from_logs(
                client,
                parsed.bucket,
                _prefer_driver_filenames(step_logs + controller_logs),
                warnings,
                max_bytes_per_log,
            )
        if effective_application_id != application_id:
            summaries = [
                _log_object_summary(parsed.bucket, obj, step_id, effective_application_id)
                for obj in objects
                if obj.get("Key")
            ]
            step_logs = [item for item in summaries if item.role == "step"]
            controller_logs = [item for item in summaries if item.role == "controller"]
        container_logs = [item for item in summaries if item.role in {"container", "executor"}]
        inferred_deploy_mode, deploy_warnings = _infer_deploy_mode(
            deploy_mode,
            step_logs,
            container_logs,
        )
        warnings.extend(deploy_warnings)

        driver_logs, driver_layout = _select_driver_logs(
            inferred_deploy_mode,
            step_logs,
            controller_logs,
            container_logs,
        )
        driver_keys = {item.key for item in driver_logs}
        executor_logs = [item for item in container_logs if item.key not in driver_keys]

        if not summaries:
            warnings.append(
                S3LogWarning(
                    code="NO_LOGS_FOUND",
                    message=f"No EMR logs found under s3://{parsed.bucket}/{cluster_prefix}.",
                    operation="ListObjectsV2",
                )
            )

        evidence = self._collect_evidence(
            client=client,
            bucket=parsed.bucket,
            logs=_logs_to_read(driver_logs, controller_logs, step_logs, executor_logs, max_logs_to_read),
            warnings=warnings,
            max_bytes_per_log=max_bytes_per_log,
        )

        return S3LogCollectionResult(
            bucket=parsed.bucket,
            prefix=parsed.prefix,
            cluster_prefix=cluster_prefix,
            cluster_id=cluster_id,
            step_id=step_id,
            application_id=effective_application_id,
            requested_deploy_mode=deploy_mode,
            inferred_deploy_mode=inferred_deploy_mode,
            driver_log_layout=driver_layout,
            discovered_logs=summaries,
            step_logs=step_logs,
            controller_logs=controller_logs,
            driver_logs=driver_logs,
            executor_logs=executor_logs,
            evidence=evidence,
            warnings=warnings,
            max_bytes_per_log=max_bytes_per_log,
        )

    def _list_objects(
        self,
        client: Any,
        bucket: str,
        prefix: str,
        warnings: list[S3LogWarning],
    ) -> list[dict[str, Any]]:
        continuation_token: str | None = None
        objects: list[dict[str, Any]] = []

        while True:
            request = {"Bucket": bucket, "Prefix": prefix}
            if continuation_token:
                request["ContinuationToken"] = continuation_token
            try:
                response = client.list_objects_v2(**request)
            except ClientError as error:
                warnings.append(_warning_from_client_error(error, "ListObjectsV2"))
                break

            objects.extend(response.get("Contents", []))
            if not response.get("IsTruncated"):
                break
            continuation_token = response.get("NextContinuationToken")
            if not continuation_token:
                break

        return objects

    def _collect_evidence(
        self,
        *,
        client: Any,
        bucket: str,
        logs: list[LogObjectSummary],
        warnings: list[S3LogWarning],
        max_bytes_per_log: int,
    ) -> list[EvidenceItem]:
        evidence: list[EvidenceItem] = []
        evidence_index = 1

        for log in logs:
            text = self._read_log_excerpt(client, bucket, log, warnings, max_bytes_per_log)
            if text is None:
                continue

            if is_suspicious_evidence_text(text):
                warnings.append(
                    S3LogWarning(
                        code="PROMPT_INJECTION_DETECTED",
                        message=f"Suspicious prompt-like text found in {log.source_uri}.",
                        operation="ScanLogExcerpt",
                    )
                )

            for rule in PATTERN_RULES:
                match = rule.regex.search(text)
                if not match:
                    continue
                evidence.append(
                    EvidenceItem(
                        id=f"ev-s3-log-{evidence_index:03d}",
                        source=_evidence_source(log),
                        source_uri=log.source_uri,
                        severity=rule.severity,
                        signal=rule.signal,
                        excerpt=redact(_excerpt_around(text, match)),
                        redacted=True,
                    )
                )
                evidence_index += 1

        return evidence

    def _infer_application_id_from_logs(
        self,
        client: Any,
        bucket: str,
        logs: list[LogObjectSummary],
        warnings: list[S3LogWarning],
        max_bytes_per_log: int,
    ) -> str | None:
        for log in logs:
            text = self._read_log_excerpt(client, bucket, log, warnings, max_bytes_per_log)
            if text is None:
                continue
            match = APPLICATION_ID_RE.search(text)
            if match:
                return match.group(0)
        return None

    def _read_log_excerpt(
        self,
        client: Any,
        bucket: str,
        log: LogObjectSummary,
        warnings: list[S3LogWarning],
        max_bytes_per_log: int,
    ) -> str | None:
        try:
            response = client.get_object(
                Bucket=bucket,
                Key=log.key,
                Range=f"bytes=0-{max_bytes_per_log - 1}",
            )
        except ClientError as error:
            warnings.append(_warning_from_client_error(error, "GetObject"))
            return None

        payload = response["Body"].read()
        if log.gzip:
            return _decode_gzip(payload)
        return payload.decode("utf-8", errors="replace")

    def _client_for(self, region: str | None) -> Any:
        return self._client or self._client_factory(region)


def _cluster_prefix(prefix: str, cluster_id: str) -> str:
    clean_prefix = prefix.strip("/")
    if clean_prefix.endswith(cluster_id):
        return f"{clean_prefix}/"
    if clean_prefix:
        return f"{clean_prefix}/{cluster_id}/"
    return f"{cluster_id}/"


def _log_object_summary(
    bucket: str,
    obj: dict[str, Any],
    step_id: str | None,
    application_id: str | None,
) -> LogObjectSummary:
    key = obj["Key"]
    return LogObjectSummary(
        key=key,
        size=obj.get("Size", 0),
        last_modified=obj.get("LastModified"),
        role=_classify_log_role(key, step_id, application_id),
        source_uri=f"s3://{bucket}/{key}",
        gzip=key.endswith(".gz"),
    )


def _classify_log_role(key: str, step_id: str | None, application_id: str | None) -> LogRole:
    lower_key = key.lower()
    filename = lower_key.rsplit("/", 1)[-1]

    if step_id and f"/steps/{step_id.lower()}/" in lower_key:
        if filename.startswith("controller"):
            return "controller"
        return "step"

    if "container_" in lower_key or "/containers/" in lower_key:
        if application_id and application_id.lower() not in lower_key:
            return "unknown"
        return "executor"

    return "unknown"


def _infer_deploy_mode(
    requested: SparkDeployMode,
    step_logs: list[LogObjectSummary],
    container_logs: list[LogObjectSummary],
) -> tuple[SparkDeployMode, list[S3LogWarning]]:
    if requested in {"client", "cluster"}:
        return requested, []

    if step_logs and not container_logs:
        return "client", []
    if container_logs and not step_logs:
        return "cluster", []
    if step_logs and container_logs:
        return (
            "unknown",
            [
                S3LogWarning(
                    code="DEPLOY_MODE_AMBIGUOUS",
                    message=(
                        "Both step logs and YARN/container logs are present; deploy mode "
                        "cannot be inferred confidently from layout alone."
                    ),
                    operation="InferDeployMode",
                )
            ],
        )
    return (
        "unknown",
        [
            S3LogWarning(
                code="DEPLOY_MODE_UNKNOWN",
                message="Deploy mode is unknown and no driver-log layout evidence was found.",
                operation="InferDeployMode",
            )
        ],
    )


def _select_driver_logs(
    deploy_mode: SparkDeployMode,
    step_logs: list[LogObjectSummary],
    controller_logs: list[LogObjectSummary],
    container_logs: list[LogObjectSummary],
) -> tuple[list[LogObjectSummary], Literal["client_step", "cluster_yarn", "unknown"]]:
    if deploy_mode == "client":
        return _mark_logs_as_driver(_prefer_driver_filenames(step_logs + controller_logs)), "client_step"
    if deploy_mode == "cluster":
        return _mark_logs_as_driver(_prefer_driver_filenames(container_logs)), "cluster_yarn"
    return [], "unknown"


def _prefer_driver_filenames(logs: list[LogObjectSummary]) -> list[LogObjectSummary]:
    preferred_names = ("stderr", "stdout", "controller", "syslog")
    preferred = [
        log
        for log in logs
        if any(log.key.lower().rsplit("/", 1)[-1].startswith(name) for name in preferred_names)
    ]
    return preferred or logs


def _mark_logs_as_driver(logs: list[LogObjectSummary]) -> list[LogObjectSummary]:
    return [log.model_copy(update={"role": "driver"}) for log in logs]


def _logs_to_read(
    driver_logs: list[LogObjectSummary],
    controller_logs: list[LogObjectSummary],
    step_logs: list[LogObjectSummary],
    executor_logs: list[LogObjectSummary],
    max_logs_to_read: int,
) -> list[LogObjectSummary]:
    ordered = []
    seen = set()
    for log in driver_logs + controller_logs + step_logs + executor_logs:
        if log.key in seen:
            continue
        ordered.append(log)
        seen.add(log.key)
        if len(ordered) >= max_logs_to_read:
            break
    return ordered


def _decode_gzip(payload: bytes) -> str:
    try:
        return zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(payload).decode(
            "utf-8",
            errors="replace",
        )
    except zlib.error:
        try:
            return gzip.decompress(payload).decode("utf-8", errors="replace")
        except (OSError, EOFError, zlib.error):
            return payload.decode("utf-8", errors="replace")


def _excerpt_around(text: str, match: re.Match[str]) -> str:
    start = max(0, match.start() - DEFAULT_EXCERPT_CHARS // 3)
    end = min(len(text), match.end() + DEFAULT_EXCERPT_CHARS)
    return text[start:end].strip()


def _evidence_source(log: LogObjectSummary) -> str:
    if log.role == "controller":
        return "controller_logs"
    if log.role == "step":
        return "driver_logs"
    if log.role == "driver":
        return "driver_logs"
    if log.role in {"container", "executor"}:
        return "executor_logs"
    return "s3_logs"


def _warning_from_client_error(error: ClientError, operation: str) -> S3LogWarning:
    error_payload = error.response.get("Error", {})
    code = error_payload.get("Code", "AWS_ERROR")
    message = error_payload.get("Message", str(error))

    if code in PERMISSION_ERROR_CODES:
        return S3LogWarning(code="PERMISSION_DENIED", message=message, operation=operation)
    if code in NOT_FOUND_ERROR_CODES:
        return S3LogWarning(code="NOT_FOUND", message=message, operation=operation)
    return S3LogWarning(code="AWS_ERROR", message=f"{code}: {message}", operation=operation)
