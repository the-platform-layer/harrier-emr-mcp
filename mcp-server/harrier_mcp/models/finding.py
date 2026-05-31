from typing import Literal

from pydantic import BaseModel, Field


FindingCategory = Literal[
    "EXECUTOR_OOM",
    "DRIVER_OOM",
    "MEMORY_OVERHEAD",
    "EXECUTOR_LOST",
    "DATA_SKEW",
    "SHUFFLE_SPILL",
    "RUNNING_JOB_DATA_DELAY",
    "RUNNING_JOB_RESOURCE_DELAY",
    "RUNNING_JOB_DB_DELAY",
    "S3_ACCESS_DENIED",
    "KMS_ACCESS_DENIED",
    "S3_PATH_MISSING",
    "DEPENDENCY_MISSING",
    "DEPENDENCY_VERSION_CONFLICT",
    "BAD_INPUT_DATA",
    "HDFS_FULL",
    "DB_CONNECTION_FAILURE",
    "DB_LOCK_TIMEOUT",
    "DB_PARTITION_HOTSPOT",
    "DB_LARGE_JOIN_SPILL",
    "DB_BAD_SQL_PLAN",
    "DB_QUERY_PERFORMANCE",
    "DB_MISSING_INDEX",
    "LIVY_SESSION_FAILURE",
    "BOOTSTRAP_FAILURE",
    "CLUSTER_CAPACITY",
    "OUTPUT_PATH_CONFLICT",
    "PYTHON_WORKER_CRASH",
    "METASTORE_ERROR",
    "EKS_DRIVER_POD_FAILED",
    "EKS_EXECUTOR_POD_EVICTED",
    "EKS_POD_PENDING",
    "EKS_IMAGE_PULL_FAILURE",
    "UNKNOWN",
]


class Finding(BaseModel):
    finding_id: str
    category: FindingCategory
    severity: str = "medium"
    confidence: float = Field(ge=0, le=1)
    summary: str
    evidence_ids: list[str] = Field(default_factory=list)
    affected_component: str | None = None
