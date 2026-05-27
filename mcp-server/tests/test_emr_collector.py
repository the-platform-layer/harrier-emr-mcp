from datetime import datetime, timezone

import boto3
import pytest
from botocore.stub import Stubber

from harrier_mcp.analyzers.emr_collector import EMRCollector, infer_spark_deploy_mode


ACCOUNT_ID = "111122223333"
REGION = "ap-southeast-2"
CLUSTER_ID = "j-1234567890ABC"
STEP_ID = "s-1234567890ABC"


def emr_client():
    return boto3.client(
        "emr",
        region_name=REGION,
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
        aws_session_token="testing",
    )


def utc(year: int, month: int, day: int, hour: int, minute: int = 0):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def test_get_cluster_details_success():
    client = emr_client()
    stubber = Stubber(client)
    stubber.add_response(
        "describe_cluster",
        {
            "Cluster": {
                "Id": CLUSTER_ID,
                "Name": "harrier-demo",
                "Status": {
                    "State": "WAITING",
                    "StateChangeReason": {"Code": "ALL_STEPS_COMPLETED", "Message": "Ready"},
                    "Timeline": {
                        "CreationDateTime": utc(2026, 5, 27, 1),
                        "ReadyDateTime": utc(2026, 5, 27, 2),
                    },
                },
                "ReleaseLabel": "emr-6.15.0",
                "Applications": [{"Name": "Spark", "Version": "3.4.1"}, {"Name": "Livy"}],
                "LogUri": "s3://harrier-demo-logs/emr/",
                "InstanceCollectionType": "INSTANCE_GROUP",
            }
        },
        {"ClusterId": CLUSTER_ID},
    )
    stubber.add_response(
        "list_instance_groups",
        {
            "InstanceGroups": [
                {
                    "Id": "ig-primary",
                    "Name": "Primary",
                    "Market": "ON_DEMAND",
                    "InstanceGroupType": "MASTER",
                    "InstanceType": "m5.xlarge",
                    "RequestedInstanceCount": 1,
                    "RunningInstanceCount": 1,
                    "Status": {"State": "RUNNING"},
                },
                {
                    "Id": "ig-core",
                    "Name": "Core",
                    "Market": "ON_DEMAND",
                    "InstanceGroupType": "CORE",
                    "InstanceType": "m5.xlarge",
                    "RequestedInstanceCount": 2,
                    "RunningInstanceCount": 2,
                    "Status": {"State": "RUNNING"},
                },
            ]
        },
        {"ClusterId": CLUSTER_ID},
    )

    with stubber:
        details = EMRCollector(client=client).get_cluster_details(ACCOUNT_ID, REGION, CLUSTER_ID)

    assert details.found is True
    assert details.name == "harrier-demo"
    assert details.status.state == "WAITING"
    assert details.release_label == "emr-6.15.0"
    assert [app.name for app in details.applications] == ["Spark", "Livy"]
    assert details.log_uri == "s3://harrier-demo-logs/emr/"
    assert details.instance_summary.requested_count == 3
    assert details.instance_summary.running_count == 3
    assert details.warnings == []


def test_get_step_details_success_infers_deploy_mode_and_job_state():
    client = emr_client()
    stubber = Stubber(client)
    stubber.add_response(
        "describe_step",
        {
            "Step": {
                "Id": STEP_ID,
                "Name": "harrier-demo-running-data-delay",
                "Config": {
                    "Jar": "command-runner.jar",
                    "Args": [
                        "spark-submit",
                        "--deploy-mode",
                        "cluster",
                        "s3://bucket/code/job.py",
                    ],
                },
                "ActionOnFailure": "CONTINUE",
                "Status": {
                    "State": "RUNNING",
                    "Timeline": {
                        "CreationDateTime": utc(2026, 5, 27, 3),
                        "StartDateTime": utc(2026, 5, 27, 3, 5),
                    },
                },
            }
        },
        {"ClusterId": CLUSTER_ID, "StepId": STEP_ID},
    )

    with stubber:
        details = EMRCollector(client=client).get_step_details(
            ACCOUNT_ID,
            REGION,
            CLUSTER_ID,
            STEP_ID,
        )

    assert details.found is True
    assert details.name == "harrier-demo-running-data-delay"
    assert details.status.state == "RUNNING"
    assert details.job_state == "running"
    assert details.inferred_deploy_mode == "cluster"
    assert details.action_on_failure == "CONTINUE"
    assert details.jar == "command-runner.jar"
    assert details.application_id is None
    assert details.warnings[0].code == "APPLICATION_ID_UNAVAILABLE"


def test_get_step_details_extracts_application_id_when_present():
    client = emr_client()
    stubber = Stubber(client)
    stubber.add_response(
        "describe_step",
        {
            "Step": {
                "Id": STEP_ID,
                "Name": "failed step",
                "Config": {"Jar": "command-runner.jar", "Args": ["spark-submit", "--deploy-mode=client"]},
                "ActionOnFailure": "CONTINUE",
                "Status": {
                    "State": "FAILED",
                    "FailureDetails": {
                        "Reason": "ApplicationFailure",
                        "Message": "YARN application application_1748300000000_0001 failed",
                        "LogFile": "s3://logs/step/stderr.gz",
                    },
                },
            }
        },
        {"ClusterId": CLUSTER_ID, "StepId": STEP_ID},
    )

    with stubber:
        details = EMRCollector(client=client).get_step_details(
            ACCOUNT_ID,
            REGION,
            CLUSTER_ID,
            STEP_ID,
        )

    assert details.job_state == "failed"
    assert details.inferred_deploy_mode == "client"
    assert details.application_id == "application_1748300000000_0001"
    assert details.failure_details.reason == "ApplicationFailure"


def test_get_step_details_missing_step_id_returns_warning_without_api_call():
    details = EMRCollector(client=emr_client()).get_step_details(
        ACCOUNT_ID,
        REGION,
        CLUSTER_ID,
        None,
    )

    assert details.found is False
    assert details.step_id is None
    assert details.warnings[0].code == "MISSING_STEP_ID"


def test_get_cluster_details_permission_denied_is_recoverable_warning():
    client = emr_client()
    stubber = Stubber(client)
    stubber.add_client_error(
        "describe_cluster",
        service_error_code="AccessDeniedException",
        service_message="User is not authorized",
        http_status_code=403,
        expected_params={"ClusterId": CLUSTER_ID},
    )

    with stubber:
        details = EMRCollector(client=client).get_cluster_details(ACCOUNT_ID, REGION, CLUSTER_ID)

    assert details.found is False
    assert details.warnings[0].code == "PERMISSION_DENIED"
    assert details.warnings[0].operation == "DescribeCluster"


def test_get_cluster_details_instance_group_permission_keeps_cluster_details():
    client = emr_client()
    stubber = Stubber(client)
    stubber.add_response(
        "describe_cluster",
        {
            "Cluster": {
                "Id": CLUSTER_ID,
                "Name": "harrier-demo",
                "Status": {"State": "WAITING"},
                "ReleaseLabel": "emr-6.15.0",
                "Applications": [{"Name": "Spark"}],
            }
        },
        {"ClusterId": CLUSTER_ID},
    )
    stubber.add_client_error(
        "list_instance_groups",
        service_error_code="AccessDeniedException",
        service_message="Denied",
        http_status_code=403,
        expected_params={"ClusterId": CLUSTER_ID},
    )

    with stubber:
        details = EMRCollector(client=client).get_cluster_details(ACCOUNT_ID, REGION, CLUSTER_ID)

    assert details.found is True
    assert details.name == "harrier-demo"
    assert details.instance_summary.requested_count == 0
    assert details.warnings[0].code == "PERMISSION_DENIED"
    assert details.warnings[0].operation == "ListInstanceGroups"


def test_get_cluster_details_not_found_is_recoverable_warning():
    client = emr_client()
    stubber = Stubber(client)
    stubber.add_client_error(
        "describe_cluster",
        service_error_code="InvalidRequestException",
        service_message=f"Cluster {CLUSTER_ID} does not exist",
        http_status_code=400,
        expected_params={"ClusterId": CLUSTER_ID},
    )

    with stubber:
        details = EMRCollector(client=client).get_cluster_details(ACCOUNT_ID, REGION, CLUSTER_ID)

    assert details.found is False
    assert details.warnings[0].code == "NOT_FOUND"


def test_get_step_details_not_found_is_recoverable_warning():
    client = emr_client()
    stubber = Stubber(client)
    stubber.add_client_error(
        "describe_step",
        service_error_code="InvalidRequestException",
        service_message=f"Step {STEP_ID} does not exist",
        http_status_code=400,
        expected_params={"ClusterId": CLUSTER_ID, "StepId": STEP_ID},
    )

    with stubber:
        details = EMRCollector(client=client).get_step_details(
            ACCOUNT_ID,
            REGION,
            CLUSTER_ID,
            STEP_ID,
        )

    assert details.found is False
    assert details.warnings[0].code == "NOT_FOUND"


def test_list_recent_steps_paginates_and_limits_results():
    client = emr_client()
    stubber = Stubber(client)
    stubber.add_response(
        "list_steps",
        {
            "Steps": [
                {
                    "Id": "s-1",
                    "Name": "first",
                    "Config": {"Jar": "command-runner.jar", "Args": ["spark-submit"]},
                    "ActionOnFailure": "CONTINUE",
                    "Status": {"State": "COMPLETED"},
                }
            ],
            "Marker": "next-page",
        },
        {"ClusterId": CLUSTER_ID},
    )
    stubber.add_response(
        "list_steps",
        {
            "Steps": [
                {
                    "Id": "s-2",
                    "Name": "second",
                    "Config": {
                        "Jar": "command-runner.jar",
                        "Args": ["spark-submit", "--conf", "spark.submit.deployMode=cluster"],
                    },
                    "ActionOnFailure": "CONTINUE",
                    "Status": {"State": "RUNNING"},
                }
            ],
        },
        {"ClusterId": CLUSTER_ID, "Marker": "next-page"},
    )

    with stubber:
        result = EMRCollector(client=client).list_recent_steps(
            ACCOUNT_ID,
            REGION,
            CLUSTER_ID,
            max_steps=2,
        )

    assert [step.step_id for step in result.steps] == ["s-1", "s-2"]
    assert result.steps[0].job_state == "completed"
    assert result.steps[1].job_state == "running"
    assert result.steps[1].inferred_deploy_mode == "cluster"
    assert result.warnings == []


def test_list_recent_steps_permission_error_returns_partial_result():
    client = emr_client()
    stubber = Stubber(client)
    stubber.add_client_error(
        "list_steps",
        service_error_code="AccessDeniedException",
        service_message="Denied",
        http_status_code=403,
        expected_params={"ClusterId": CLUSTER_ID},
    )

    with stubber:
        result = EMRCollector(client=client).list_recent_steps(ACCOUNT_ID, REGION, CLUSTER_ID)

    assert result.steps == []
    assert result.warnings[0].code == "PERMISSION_DENIED"


def test_infer_spark_deploy_mode_variants():
    assert infer_spark_deploy_mode(["spark-submit", "--deploy-mode", "cluster"]) == "cluster"
    assert infer_spark_deploy_mode(["spark-submit", "--deploy-mode=client"]) == "client"
    assert infer_spark_deploy_mode(["--conf", "spark.submit.deployMode=cluster"]) == "cluster"
    assert infer_spark_deploy_mode(["--conf", "spark.executor.instances=2"]) == "unknown"


def test_collector_rejects_invalid_account_id():
    with pytest.raises(ValueError):
        EMRCollector(client=emr_client()).list_recent_steps("not-an-account", REGION, CLUSTER_ID)
