from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SparkDeployMode = Literal["client", "cluster", "unknown"]
SparkJobState = Literal["running", "completed", "failed", "unknown"]
SparkRuntime = Literal["emr_ec2", "emr_serverless", "emr_eks"]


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


class RuntimeTargetModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmrEc2Target(RuntimeTargetModel):
    cluster_id: str
    step_id: str | None = None
    yarn_application_id: str | None = None


class EmrServerlessTarget(RuntimeTargetModel):
    serverless_application_id: str
    job_run_id: str
    attempt: int | None = Field(default=None, ge=1)


class EmrEksTarget(RuntimeTargetModel):
    virtual_cluster_id: str
    job_run_id: str
    eks_cluster_name: str | None = None
    namespace: str | None = None


RuntimeTarget = EmrEc2Target | EmrServerlessTarget | EmrEksTarget


class InvestigationInput(BaseModel):
    account_id: str = Field(pattern=r"^\d{12}$")
    region: str
    runtime: SparkRuntime = "emr_ec2"
    target: RuntimeTarget | None = None
    # Backward-compatible flat EC2 fields. New callers should prefer target.
    cluster_id: str | None = None
    deploy_mode: SparkDeployMode = "unknown"
    job_state: SparkJobState = "unknown"
    yarn_application_id: str | None = None
    # Deprecated EC2 alias retained for existing DevOps Agent prompts and tests.
    application_id: str | None = None
    step_id: str | None = None
    time_window: TimeWindow | None = None
    repo: RepoContext | None = None
    database_connection: str | None = None
    diagnostic_signals: RunningJobDiagnosticSignals | None = None
    create_pr: bool = False

    @model_validator(mode="after")
    def normalize_runtime_target(self) -> "InvestigationInput":
        if self.runtime == "emr_ec2":
            self._normalize_ec2_target()
        elif self.runtime == "emr_serverless":
            self._validate_serverless_target()
        elif self.runtime == "emr_eks":
            self._validate_eks_target()
        return self

    @property
    def spark_application_id(self) -> str | None:
        """Runtime-neutral Spark/YARN application id when one exists."""

        return self.yarn_application_id

    @property
    def serverless_application_id(self) -> str | None:
        if isinstance(self.target, EmrServerlessTarget):
            return self.target.serverless_application_id
        return None

    @property
    def job_run_id(self) -> str | None:
        if isinstance(self.target, (EmrServerlessTarget, EmrEksTarget)):
            return self.target.job_run_id
        return None

    @property
    def attempt(self) -> int | None:
        if isinstance(self.target, EmrServerlessTarget):
            return self.target.attempt
        return None

    @property
    def virtual_cluster_id(self) -> str | None:
        if isinstance(self.target, EmrEksTarget):
            return self.target.virtual_cluster_id
        return None

    def _normalize_ec2_target(self) -> None:
        if self.target is not None and not isinstance(self.target, EmrEc2Target):
            raise ValueError("runtime='emr_ec2' requires an EMR EC2 target.")

        if self.target is not None:
            self._merge_flat_field("cluster_id", self.target.cluster_id)
            self._merge_flat_field("step_id", self.target.step_id)
            self._merge_flat_field("yarn_application_id", self.target.yarn_application_id)

        if (
            self.application_id is not None
            and self.yarn_application_id is not None
            and self.application_id != self.yarn_application_id
        ):
            raise ValueError("application_id and yarn_application_id refer to the same EC2 value.")
        if self.yarn_application_id is None and self.application_id is not None:
            self.yarn_application_id = self.application_id

        if self.cluster_id is None:
            raise ValueError(
                "runtime='emr_ec2' requires cluster_id, either as a flat field or in target."
            )

        self.target = EmrEc2Target(
            cluster_id=self.cluster_id,
            step_id=self.step_id,
            yarn_application_id=self.yarn_application_id,
        )

    def _validate_serverless_target(self) -> None:
        self._reject_ec2_flat_fields("emr_serverless")
        if not isinstance(self.target, EmrServerlessTarget):
            raise ValueError(
                "runtime='emr_serverless' requires target.serverless_application_id "
                "and target.job_run_id."
            )

    def _validate_eks_target(self) -> None:
        self._reject_ec2_flat_fields("emr_eks")
        if not isinstance(self.target, EmrEksTarget):
            raise ValueError(
                "runtime='emr_eks' requires target.virtual_cluster_id and target.job_run_id."
            )

    def _merge_flat_field(self, field_name: str, target_value: str | None) -> None:
        current = getattr(self, field_name)
        if current is not None and target_value is not None and current != target_value:
            raise ValueError(f"Conflicting {field_name} values were provided.")
        if current is None and target_value is not None:
            setattr(self, field_name, target_value)

    def _reject_ec2_flat_fields(self, runtime: SparkRuntime) -> None:
        rejected = [
            field_name
            for field_name in (
                "cluster_id",
                "step_id",
                "application_id",
                "yarn_application_id",
            )
            if getattr(self, field_name) is not None
        ]
        if rejected:
            joined = ", ".join(rejected)
            raise ValueError(f"runtime='{runtime}' does not accept EC2 field(s): {joined}.")


class Investigation(BaseModel):
    investigation_id: str
    account_id: str
    region: str
    runtime: SparkRuntime = "emr_ec2"
    target: RuntimeTarget | None = None
    cluster_id: str | None = None
    deploy_mode: SparkDeployMode = "unknown"
    job_state: SparkJobState = "unknown"
    yarn_application_id: str | None = None
    application_id: str | None = None
    step_id: str | None = None
    status: Literal["running", "completed", "failed"] = "running"
    warnings: list[str] = Field(default_factory=list)
