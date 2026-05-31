from __future__ import annotations

import gzip
import zlib
from collections.abc import Callable
from typing import Any, Literal

import boto3
from botocore.exceptions import ClientError
from pydantic import BaseModel, Field

from harrier_mcp.analyzers.log_scanner import scan_log_text
from harrier_mcp.analyzers.log_sources import LogSource, evidence_source_for_role
from harrier_mcp.models.evidence import EvidenceItem


DEFAULT_MAX_BYTES_PER_LOG = 64 * 1024
DEFAULT_MAX_OBJECTS = 100

S3LogSourceWarningCode = Literal[
    "INVALID_LOG_SOURCE",
    "PERMISSION_DENIED",
    "NOT_FOUND",
    "AWS_ERROR",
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


class S3LogSourceWarning(BaseModel):
    code: S3LogSourceWarningCode
    message: str
    operation: str | None = None
    recoverable: bool = True


class S3ObjectDiscoveryResult(BaseModel):
    objects: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[S3LogSourceWarning] = Field(default_factory=list)


class S3LogSourceCollectionResult(BaseModel):
    evidence: list[EvidenceItem] = Field(default_factory=list)
    warnings: list[S3LogSourceWarning] = Field(default_factory=list)
    max_bytes_per_log: int = DEFAULT_MAX_BYTES_PER_LOG


def create_s3_client(region: str | None = None):
    return boto3.client("s3", region_name=region)


class S3LogSourceCollector:
    def __init__(
        self,
        client: Any | None = None,
        client_factory: Callable[[str | None], Any] = create_s3_client,
    ) -> None:
        self._client = client
        self._client_factory = client_factory

    def list_objects(
        self,
        *,
        bucket: str,
        prefix: str,
        region: str | None = None,
        max_objects: int = DEFAULT_MAX_OBJECTS,
    ) -> S3ObjectDiscoveryResult:
        client = self._client_for(region)
        continuation_token: str | None = None
        objects: list[dict[str, Any]] = []
        warnings: list[S3LogSourceWarning] = []

        while len(objects) < max_objects:
            request = {"Bucket": bucket, "Prefix": prefix, "MaxKeys": min(1000, max_objects)}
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

        return S3ObjectDiscoveryResult(objects=objects[:max_objects], warnings=warnings)

    def collect_logs(
        self,
        *,
        log_sources: list[LogSource],
        region: str | None = None,
        max_bytes_per_log: int = DEFAULT_MAX_BYTES_PER_LOG,
    ) -> S3LogSourceCollectionResult:
        client = self._client_for(region)
        evidence = []
        warnings: list[S3LogSourceWarning] = []
        evidence_index = 1

        for source in log_sources:
            if source.backend != "s3" or not source.bucket or not source.key:
                warnings.append(
                    S3LogSourceWarning(
                        code="INVALID_LOG_SOURCE",
                        message=f"Invalid S3 log source: {source.source_uri}.",
                        operation="ValidateLogSource",
                    )
                )
                continue

            text = self._read_log_excerpt(client, source, warnings, max_bytes_per_log)
            if text is None:
                continue
            scan_result = scan_log_text(
                text=text,
                source=evidence_source_for_role(source.role),
                source_uri=source.source_uri,
                evidence_index=evidence_index,
                id_prefix="ev-s3-source-log",
            )
            if scan_result.prompt_injection_detected:
                warnings.append(
                    S3LogSourceWarning(
                        code="PROMPT_INJECTION_DETECTED",
                        message=f"Suspicious prompt-like text found in {source.source_uri}.",
                        operation="ScanLogExcerpt",
                    )
                )
            evidence.extend(scan_result.evidence)
            evidence_index = scan_result.next_index

        return S3LogSourceCollectionResult(
            evidence=evidence,
            warnings=warnings,
            max_bytes_per_log=max_bytes_per_log,
        )

    def _read_log_excerpt(
        self,
        client: Any,
        source: LogSource,
        warnings: list[S3LogSourceWarning],
        max_bytes_per_log: int,
    ) -> str | None:
        try:
            response = client.get_object(
                Bucket=source.bucket,
                Key=source.key,
                Range=f"bytes=0-{max_bytes_per_log - 1}",
            )
        except ClientError as error:
            warnings.append(_warning_from_client_error(error, "GetObject"))
            return None

        payload = response["Body"].read()
        if source.gzip:
            return _decode_gzip(payload)
        return payload.decode("utf-8", errors="replace")

    def _client_for(self, region: str | None) -> Any:
        return self._client or self._client_factory(region)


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


def _warning_from_client_error(error: ClientError, operation: str) -> S3LogSourceWarning:
    error_payload = error.response.get("Error", {})
    code = error_payload.get("Code", "AWS_ERROR")
    message = error_payload.get("Message", str(error))

    if code in PERMISSION_ERROR_CODES:
        return S3LogSourceWarning(code="PERMISSION_DENIED", message=message, operation=operation)
    if code in NOT_FOUND_ERROR_CODES:
        return S3LogSourceWarning(code="NOT_FOUND", message=message, operation=operation)
    return S3LogSourceWarning(code="AWS_ERROR", message=f"{code}: {message}", operation=operation)
