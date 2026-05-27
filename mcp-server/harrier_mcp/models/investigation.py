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
