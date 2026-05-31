from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from harrier_mcp.models.investigation import SparkRuntime


LogBackend = Literal["s3", "cloudwatch"]
LogRole = Literal[
    "step",
    "controller",
    "driver",
    "executor",
    "container",
    "submitter",
    "unknown",
]


class LogSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    runtime: SparkRuntime
    backend: LogBackend
    role: LogRole = "unknown"
    source_uri: str
    size: int = 0
    last_modified: datetime | None = None
    gzip: bool = False
    bucket: str | None = None
    key: str | None = None
    log_group: str | None = None
    log_stream: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)


def evidence_source_for_role(role: LogRole) -> str:
    if role in {"controller", "submitter"}:
        return "controller_logs"
    if role in {"step", "driver"}:
        return "driver_logs"
    if role in {"container", "executor"}:
        return "executor_logs"
    return "logs"
