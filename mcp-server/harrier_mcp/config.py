"""Runtime configuration for Harrier MCP."""

import os
from typing import Literal

from pydantic import BaseModel, Field


class HarrierConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000
    streamable_http_path: str = "/mcp"
    transport: Literal["stdio", "sse", "streamable-http"] = "streamable-http"
    aws_region: str = "ap-southeast-2"
    storage_backend: str = "local"
    s3_store_bucket: str | None = None
    s3_store_prefix: str = "investigations"
    enable_bedrock_reasoning: bool = False
    allow_pr_creation: bool = False
    pr_repo_allowlist: list[str] = Field(default_factory=list)
    github_token: str | None = None
    github_api_url: str = "https://api.github.com"

    @classmethod
    def from_env(cls) -> "HarrierConfig":
        return cls(
            host=os.getenv("HARRIER_MCP_HOST", "127.0.0.1"),
            port=int(os.getenv("HARRIER_MCP_PORT", "8000")),
            streamable_http_path=os.getenv("HARRIER_MCP_PATH", "/mcp"),
            transport=os.getenv("HARRIER_MCP_TRANSPORT", "streamable-http"),
            aws_region=os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "ap-southeast-2")),
            storage_backend=os.getenv("HARRIER_STORAGE_BACKEND", "local"),
            s3_store_bucket=_env_optional_str("HARRIER_S3_STORE_BUCKET"),
            s3_store_prefix=os.getenv("HARRIER_S3_STORE_PREFIX", "investigations").strip("/")
            or "investigations",
            enable_bedrock_reasoning=_env_bool("HARRIER_ENABLE_BEDROCK_REASONING", False),
            allow_pr_creation=_env_bool("HARRIER_ALLOW_PR_CREATION", False),
            pr_repo_allowlist=_env_list("HARRIER_PR_REPO_ALLOWLIST"),
            github_token=_env_optional_str("HARRIER_GITHUB_TOKEN") or _env_optional_str("GITHUB_TOKEN"),
            github_api_url=os.getenv("HARRIER_GITHUB_API_URL", "https://api.github.com"),
        )


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


def _env_list(name: str) -> list[str]:
    value = os.getenv(name, "")
    return [item.strip() for item in value.split(",") if item.strip()]


def _env_optional_str(name: str) -> str | None:
    value = os.getenv(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
