from typing import Literal

from pydantic import BaseModel, Field


RecommendationType = Literal[
    "SPARK_CONFIG",
    "CODE",
    "DEPENDENCY",
    "IAM",
    "KMS",
    "DB",
    "CLUSTER",
    "DAG",
    "JOB_CONFIG",
    "OBSERVABILITY",
    "KUBERNETES",
    "RUNBOOK",
]


class PatchHint(BaseModel):
    file: str | None = None
    changes: list[str] = Field(default_factory=list)


class Recommendation(BaseModel):
    recommendation_id: str
    type: RecommendationType
    title: str
    reason: str
    risk: Literal["low", "medium", "high"] = "medium"
    pr_ready: bool = False
    validation_steps: list[str] = Field(default_factory=list)
    rollback_steps: list[str] = Field(default_factory=list)
    patch_hint: PatchHint | None = None
