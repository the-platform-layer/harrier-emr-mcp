"""Runtime configuration for Harrier MCP."""

from pydantic import BaseModel


class HarrierConfig(BaseModel):
    aws_region: str = "ap-southeast-2"
    storage_backend: str = "local"
    enable_bedrock_reasoning: bool = False
    allow_pr_creation: bool = False

