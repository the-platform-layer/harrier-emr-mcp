from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SparkDeployMode = Literal["client", "cluster", "unknown"]
SparkJobState = Literal["running", "completed", "failed", "unknown"]


class TimeWindow(BaseModel):
    start: datetime
    end: datetime


class RepoContext(BaseModel):
    provider: Literal["github", "gitlab"] = "github"
    owner: str
    name: str
    branch: str = "main"


class RunningJobDiagnosticSignals(BaseModel):
    elapsed_minutes: float | None = Field(default=None, ge=0)
    active_stage_count: int | None = Field(default=None, ge=0)
    active_task_count: int | None = Field(default=None, ge=0)
    max_task_runtime_minutes: float | None = Field(default=None, ge=0)
    median_task_runtime_minutes: float | None = Field(default=None, ge=0)
    skew_ratio: float | None = Field(default=None, ge=0)
    shuffle_spill_mb: float | None = Field(default=None, ge=0)
    input_gb: float | None = Field(default=None, ge=0)
    pending_containers: int | None = Field(default=None, ge=0)
    yarn_memory_available_percent: float | None = Field(default=None, ge=0, le=100)
    executor_failures: int | None = Field(default=None, ge=0)
    node_unhealthy_count: int | None = Field(default=None, ge=0)
    jdbc_stage_active: bool | None = None
    active_db_query_seconds: float | None = Field(default=None, ge=0)
    db_wait_event: str | None = None
    db_plan_summary: str | None = None


class InvestigationInput(BaseModel):
    account_id: str = Field(pattern=r"^\d{12}$")
    region: str
    cluster_id: str
    deploy_mode: SparkDeployMode = "unknown"
    job_state: SparkJobState = "unknown"
    application_id: str | None = None
    step_id: str | None = None
    time_window: TimeWindow | None = None
    repo: RepoContext | None = None
    database_connection: str | None = None
    diagnostic_signals: RunningJobDiagnosticSignals | None = None
    create_pr: bool = False


class Investigation(BaseModel):
    investigation_id: str
    account_id: str
    region: str
    cluster_id: str
    deploy_mode: SparkDeployMode = "unknown"
    job_state: SparkJobState = "unknown"
    application_id: str | None = None
    step_id: str | None = None
    status: Literal["running", "completed", "failed"] = "running"
    warnings: list[str] = Field(default_factory=list)
