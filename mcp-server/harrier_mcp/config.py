"""Runtime configuration for Harrier MCP."""

import os
from typing import Literal

from pydantic import BaseModel


class HarrierConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000
    streamable_http_path: str = "/mcp"
    transport: Literal["stdio", "sse", "streamable-http"] = "streamable-http"
    aws_region: str = "ap-southeast-2"
    storage_backend: str = "local"
    enable_bedrock_reasoning: bool = False
    allow_pr_creation: bool = False

    @classmethod
    def from_env(cls) -> "HarrierConfig":
        return cls(
            host=os.getenv("HARRIER_MCP_HOST", "127.0.0.1"),
            port=int(os.getenv("HARRIER_MCP_PORT", "8000")),
            streamable_http_path=os.getenv("HARRIER_MCP_PATH", "/mcp"),
            transport=os.getenv("HARRIER_MCP_TRANSPORT", "streamable-http"),
            aws_region=os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "ap-southeast-2")),
            storage_backend=os.getenv("HARRIER_STORAGE_BACKEND", "local"),
            enable_bedrock_reasoning=_env_bool("HARRIER_ENABLE_BEDROCK_REASONING", False),
            allow_pr_creation=_env_bool("HARRIER_ALLOW_PR_CREATION", False),
        )


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "on"}
