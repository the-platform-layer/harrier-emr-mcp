from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, Literal

import boto3
from botocore.exceptions import ClientError
from pydantic import BaseModel, Field

from harrier_mcp.analyzers.log_scanner import scan_log_text
from harrier_mcp.analyzers.log_sources import LogSource, evidence_source_for_role
from harrier_mcp.models.evidence import EvidenceItem


DEFAULT_MAX_EVENTS_PER_STREAM = 200
DEFAULT_MAX_CHARS_PER_STREAM = 64 * 1024
DEFAULT_MAX_STREAMS = 100

CloudWatchLogWarningCode = Literal[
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
NOT_FOUND_ERROR_CODES = {
    "ResourceNotFoundException",
    "ResourceNotFound",
    "LogGroupNotFoundException",
    "LogStreamNotFoundException",
}


class CloudWatchLogWarning(BaseModel):
    code: CloudWatchLogWarningCode
    message: str
    operation: str | None = None
    recoverable: bool = True


class CloudWatchLogEvent(BaseModel):
    log_group: str
    log_stream: str
    timestamp: datetime | None = None
    message: str


class CloudWatchLogStreamDiscoveryResult(BaseModel):
    log_streams: list[str] = Field(default_factory=list)
    warnings: list[CloudWatchLogWarning] = Field(default_factory=list)


class CloudWatchLogCollectionResult(BaseModel):
    evidence: list[EvidenceItem] = Field(default_factory=list)
    events: list[CloudWatchLogEvent] = Field(default_factory=list)
    warnings: list[CloudWatchLogWarning] = Field(default_factory=list)
    max_events_per_stream: int = DEFAULT_MAX_EVENTS_PER_STREAM
    max_chars_per_stream: int = DEFAULT_MAX_CHARS_PER_STREAM


def create_logs_client(region: str | None = None):
    return boto3.client("logs", region_name=region)


class CloudWatchLogCollector:
    def __init__(
        self,
        client: Any | None = None,
        client_factory: Callable[[str | None], Any] = create_logs_client,
    ) -> None:
        self._client = client
        self._client_factory = client_factory

    def discover_log_streams(
        self,
        *,
        log_group: str,
        log_stream_prefix: str = "",
        region: str | None = None,
        max_streams: int = DEFAULT_MAX_STREAMS,
    ) -> CloudWatchLogStreamDiscoveryResult:
        client = self._client_for(region)
        request = {
            "logGroupName": log_group,
            "limit": min(max_streams, 50),
        }
        if log_stream_prefix:
            request["logStreamNamePrefix"] = log_stream_prefix

        try:
            response = client.describe_log_streams(**request)
        except ClientError as error:
            return CloudWatchLogStreamDiscoveryResult(
                warnings=[_warning_from_client_error(error, "DescribeLogStreams")]
            )

        return CloudWatchLogStreamDiscoveryResult(
            log_streams=[
                stream["logStreamName"]
                for stream in response.get("logStreams", [])[:max_streams]
                if stream.get("logStreamName")
            ]
        )

    def collect_logs(
        self,
        *,
        log_sources: list[LogSource],
        region: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        max_events_per_stream: int = DEFAULT_MAX_EVENTS_PER_STREAM,
        max_chars_per_stream: int = DEFAULT_MAX_CHARS_PER_STREAM,
    ) -> CloudWatchLogCollectionResult:
        client = self._client_for(region)
        evidence: list[EvidenceItem] = []
        events: list[CloudWatchLogEvent] = []
        warnings: list[CloudWatchLogWarning] = []
        evidence_index = 1

        for source in log_sources:
            if source.backend != "cloudwatch" or not source.log_group or not source.log_stream:
                warnings.append(
                    CloudWatchLogWarning(
                        code="INVALID_LOG_SOURCE",
                        message=f"Invalid CloudWatch log source: {source.source_uri}.",
                        operation="ValidateLogSource",
                    )
                )
                continue

            stream_events = self._get_events(
                client=client,
                source=source,
                warnings=warnings,
                start_time=start_time,
                end_time=end_time,
                max_events_per_stream=max_events_per_stream,
            )
            bounded_text = _bounded_stream_text(stream_events, max_chars_per_stream)
            events.extend(
                CloudWatchLogEvent(
                    log_group=source.log_group,
                    log_stream=source.log_stream,
                    timestamp=_event_timestamp(event),
                    message=event.get("message", ""),
                )
                for event in stream_events
            )
            scan_result = scan_log_text(
                text=bounded_text,
                source=evidence_source_for_role(source.role),
                source_uri=source.source_uri,
                evidence_index=evidence_index,
                id_prefix="ev-cloudwatch-log",
            )
            if scan_result.prompt_injection_detected:
                warnings.append(
                    CloudWatchLogWarning(
                        code="PROMPT_INJECTION_DETECTED",
                        message=f"Suspicious prompt-like text found in {source.source_uri}.",
                        operation="ScanLogEvents",
                    )
                )
            evidence.extend(scan_result.evidence)
            evidence_index = scan_result.next_index

        return CloudWatchLogCollectionResult(
            evidence=evidence,
            events=events,
            warnings=warnings,
            max_events_per_stream=max_events_per_stream,
            max_chars_per_stream=max_chars_per_stream,
        )

    def _get_events(
        self,
        *,
        client: Any,
        source: LogSource,
        warnings: list[CloudWatchLogWarning],
        start_time: datetime | None,
        end_time: datetime | None,
        max_events_per_stream: int,
    ) -> list[dict[str, Any]]:
        request = {
            "logGroupName": source.log_group,
            "logStreamName": source.log_stream,
            "startFromHead": True,
            "limit": max_events_per_stream,
        }
        if start_time is not None:
            request["startTime"] = _millis(start_time)
        if end_time is not None:
            request["endTime"] = _millis(end_time)

        try:
            response = client.get_log_events(**request)
        except ClientError as error:
            warnings.append(_warning_from_client_error(error, "GetLogEvents"))
            return []

        return response.get("events", [])

    def _client_for(self, region: str | None) -> Any:
        return self._client or self._client_factory(region)


def _bounded_stream_text(events: list[dict[str, Any]], max_chars: int) -> str:
    chunks: list[str] = []
    remaining = max_chars
    for event in events:
        if remaining <= 0:
            break
        message = event.get("message", "")
        if len(message) > remaining:
            chunks.append(message[:remaining])
            break
        chunks.append(message)
        remaining -= len(message)
    return "\n".join(chunks)


def _event_timestamp(event: dict[str, Any]) -> datetime | None:
    timestamp = event.get("timestamp")
    if timestamp is None:
        return None
    return datetime.fromtimestamp(timestamp / 1000, tz=timezone.utc)


def _millis(value: datetime) -> int:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return int(value.astimezone(timezone.utc).timestamp() * 1000)


def _warning_from_client_error(error: ClientError, operation: str) -> CloudWatchLogWarning:
    error_payload = error.response.get("Error", {})
    code = error_payload.get("Code", "AWS_ERROR")
    message = error_payload.get("Message", str(error))

    if code in PERMISSION_ERROR_CODES:
        return CloudWatchLogWarning(code="PERMISSION_DENIED", message=message, operation=operation)
    if code in NOT_FOUND_ERROR_CODES:
        return CloudWatchLogWarning(code="NOT_FOUND", message=message, operation=operation)
    return CloudWatchLogWarning(code="AWS_ERROR", message=f"{code}: {message}", operation=operation)
