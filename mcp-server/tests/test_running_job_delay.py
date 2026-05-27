import pytest
from pydantic import ValidationError

from harrier_mcp.tools.start_investigation import start_emr_investigation


BASE_REQUEST = {
    "account_id": "111122223333",
    "region": "ap-southeast-2",
    "cluster_id": "j-XXXXXXXXXXXXX",
    "job_state": "running",
}


def test_running_job_data_delay_classification():
    result = start_emr_investigation(
        {
            **BASE_REQUEST,
            "diagnostic_signals": {
                "active_stage_count": 1,
                "active_task_count": 2,
                "max_task_runtime_minutes": 24,
                "median_task_runtime_minutes": 3,
                "skew_ratio": 12,
                "shuffle_spill_mb": 2048,
            },
        }
    )

    assert result.root_cause.category == "RUNNING_JOB_DATA_DELAY"
    assert result.root_cause.affected_component == "spark"
    assert result.root_cause.confidence >= 0.8
    assert {item.source for item in result.evidence_summary} == {"spark"}
    assert any(recommendation.type == "CODE" for recommendation in result.recommendations)


def test_running_job_resource_delay_classification():
    result = start_emr_investigation(
        {
            **BASE_REQUEST,
            "diagnostic_signals": {
                "pending_containers": 8,
                "yarn_memory_available_percent": 4.5,
                "executor_failures": 3,
            },
        }
    )

    assert result.root_cause.category == "RUNNING_JOB_RESOURCE_DELAY"
    assert result.root_cause.affected_component == "cluster"
    assert result.root_cause.confidence >= 0.75
    assert any(item.source == "yarn" for item in result.evidence_summary)
    assert any(recommendation.type == "RUNBOOK" for recommendation in result.recommendations)


def test_running_job_db_delay_classification():
    result = start_emr_investigation(
        {
            **BASE_REQUEST,
            "database_connection": "demo-postgres",
            "diagnostic_signals": {
                "jdbc_stage_active": True,
                "active_db_query_seconds": 900,
                "db_wait_event": "IO:DataFileRead",
                "db_plan_summary": "sequential scan over orders_fact",
            },
        }
    )

    assert result.root_cause.category == "RUNNING_JOB_DB_DELAY"
    assert result.root_cause.affected_component == "database"
    assert result.root_cause.confidence >= 0.9
    assert any(item.source == "db" for item in result.evidence_summary)
    assert any(recommendation.type == "DB" for recommendation in result.recommendations)


def test_running_job_without_signals_returns_evidence_gap():
    result = start_emr_investigation(BASE_REQUEST)

    assert result.root_cause.category == "UNKNOWN"
    assert result.root_cause.confidence == 0.1
    assert "not yet have enough" in result.root_cause.summary
    assert result.recommendations[0].type == "RUNBOOK"


def test_non_running_job_keeps_static_placeholder_path():
    result = start_emr_investigation(
        {
            **BASE_REQUEST,
            "job_state": "failed",
            "diagnostic_signals": {
                "pending_containers": 8,
            },
        }
    )

    assert result.root_cause.category == "UNKNOWN"
    assert result.evidence_summary == []


def test_diagnostic_signal_validation_rejects_invalid_percentage():
    with pytest.raises(ValidationError):
        start_emr_investigation(
            {
                **BASE_REQUEST,
                "diagnostic_signals": {
                    "yarn_memory_available_percent": 130,
                },
            }
        )
