import pytest
from pydantic import ValidationError

from harrier_mcp.analyzers.emr_eks_collector import (
    EksJobRunDetails,
    EksJobRunsResult,
    EksVirtualClusterDetails,
)
from harrier_mcp.models.investigation import (
    EmrEc2Target,
    EmrEksTarget,
    EmrServerlessTarget,
)
from harrier_mcp.models.tool_contracts import StartInvestigationRequest
from harrier_mcp.storage.local import MemoryInvestigationStore
from harrier_mcp.tools.start_investigation import InvestigationServices, start_emr_investigation


BASE = {
    "account_id": "111122223333",
    "region": "ap-southeast-2",
}


def test_legacy_ec2_flat_request_defaults_to_emr_ec2_target():
    request = StartInvestigationRequest.model_validate(
        {
            **BASE,
            "cluster_id": "j-1234567890ABC",
            "step_id": "s-1234567890ABC",
            "application_id": "application_1748300000000_0001",
        }
    )

    assert request.runtime == "emr_ec2"
    assert request.cluster_id == "j-1234567890ABC"
    assert request.step_id == "s-1234567890ABC"
    assert request.yarn_application_id == "application_1748300000000_0001"
    assert request.spark_application_id == "application_1748300000000_0001"
    assert request.target == EmrEc2Target(
        cluster_id="j-1234567890ABC",
        step_id="s-1234567890ABC",
        yarn_application_id="application_1748300000000_0001",
    )


def test_ec2_target_populates_backward_compatible_flat_fields():
    request = StartInvestigationRequest.model_validate(
        {
            **BASE,
            "runtime": "emr_ec2",
            "target": {
                "cluster_id": "j-1234567890ABC",
                "step_id": "s-1234567890ABC",
                "yarn_application_id": "application_1748300000000_0001",
            },
        }
    )

    assert request.cluster_id == "j-1234567890ABC"
    assert request.step_id == "s-1234567890ABC"
    assert request.yarn_application_id == "application_1748300000000_0001"


def test_ec2_target_rejects_conflicting_flat_fields():
    with pytest.raises(ValidationError):
        StartInvestigationRequest.model_validate(
            {
                **BASE,
                "runtime": "emr_ec2",
                "cluster_id": "j-FLAT",
                "target": {"cluster_id": "j-TARGET"},
            }
        )


def test_ec2_still_requires_cluster_id():
    with pytest.raises(ValidationError):
        StartInvestigationRequest.model_validate(BASE)


def test_serverless_target_is_valid_without_ec2_fields():
    request = StartInvestigationRequest.model_validate(
        {
            **BASE,
            "runtime": "emr_serverless",
            "target": {
                "serverless_application_id": "00f1abcd2efg3hij",
                "job_run_id": "00f1abcd2efg3hij-000001",
                "attempt": 2,
            },
        }
    )

    assert isinstance(request.target, EmrServerlessTarget)
    assert request.cluster_id is None
    assert request.serverless_application_id == "00f1abcd2efg3hij"
    assert request.job_run_id == "00f1abcd2efg3hij-000001"
    assert request.attempt == 2


def test_serverless_target_rejects_ec2_flat_fields():
    with pytest.raises(ValidationError):
        StartInvestigationRequest.model_validate(
            {
                **BASE,
                "runtime": "emr_serverless",
                "cluster_id": "j-1234567890ABC",
                "target": {
                    "serverless_application_id": "00f1abcd2efg3hij",
                    "job_run_id": "00f1abcd2efg3hij-000001",
                },
            }
        )


def test_serverless_runtime_rejects_eks_target_shape():
    with pytest.raises(ValidationError):
        StartInvestigationRequest.model_validate(
            {
                **BASE,
                "runtime": "emr_serverless",
                "target": {
                    "virtual_cluster_id": "vc-1234567890abcdef0",
                    "job_run_id": "job-run-123",
                },
            }
        )


def test_eks_target_is_valid_without_ec2_fields():
    request = StartInvestigationRequest.model_validate(
        {
            **BASE,
            "runtime": "emr_eks",
            "target": {
                "virtual_cluster_id": "vc-1234567890abcdef0",
                "job_run_id": "job-run-123",
                "eks_cluster_name": "analytics-dev",
                "namespace": "emr-jobs",
            },
        }
    )

    assert isinstance(request.target, EmrEksTarget)
    assert request.virtual_cluster_id == "vc-1234567890abcdef0"
    assert request.job_run_id == "job-run-123"
    assert request.cluster_id is None


def test_eks_target_rejects_serverless_shape():
    with pytest.raises(ValidationError):
        StartInvestigationRequest.model_validate(
            {
                **BASE,
                "runtime": "emr_eks",
                "target": {
                    "serverless_application_id": "00f1abcd2efg3hij",
                    "job_run_id": "00f1abcd2efg3hij-000001",
                },
            }
        )


class FakeEksCollector:
    def describe_virtual_cluster(self, account_id, region, virtual_cluster_id):
        return EksVirtualClusterDetails(
            account_id=account_id,
            region=region,
            virtual_cluster_id=virtual_cluster_id,
            eks_cluster_id="analytics-dev",
            namespace="emr-jobs",
        )

    def describe_job_run(self, account_id, region, virtual_cluster_id, job_run_id):
        return EksJobRunDetails(
            account_id=account_id,
            region=region,
            virtual_cluster_id=virtual_cluster_id,
            job_run_id=job_run_id,
            state="FAILED",
            normalized_job_state="failed",
            release_label="emr-7.2.0-latest",
            execution_role_arn="arn:aws:iam::111122223333:role/emr-eks-job-role",
        )

    def list_job_runs(self, account_id, region, virtual_cluster_id):
        return EksJobRunsResult(
            account_id=account_id,
            region=region,
            virtual_cluster_id=virtual_cluster_id,
        )


class FailingEc2Collector:
    def __getattr__(self, name):
        raise AssertionError("EC2 collector should not be called for emr_eks runtime")


def test_eks_runtime_uses_eks_provider_without_ec2_calls():
    store = MemoryInvestigationStore()

    response = start_emr_investigation(
        {
            **BASE,
            "runtime": "emr_eks",
            "target": {
                "virtual_cluster_id": "vc-1234567890abcdef0",
                "job_run_id": "job-run-123",
            },
        },
        services=InvestigationServices(
            emr_collector=FailingEc2Collector(),
            eks_collector=FakeEksCollector(),
            store=store,
            investigation_id_factory=lambda: "inv-eks-target",
        ),
    )

    assert response.root_cause.category == "UNKNOWN"
    assert response.request["runtime"] == "emr_eks"
    assert response.request["target"]["job_run_id"] == "job-run-123"
    assert any("no S3 or CloudWatch log configuration" in warning for warning in response.warnings)
