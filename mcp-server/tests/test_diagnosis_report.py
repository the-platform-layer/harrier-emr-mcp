from harrier_mcp.models.report import (
    INITIAL_TRIAGE_NOTICE,
    DiagnosisArea,
    DiagnosisConfidence,
    DiagnosisPhase,
    DiagnosisReport,
    DiagnosisStatus,
)
from harrier_mcp.storage.local import MemoryInvestigationStore
from harrier_mcp.tools.get_report import get_investigation_report
from harrier_mcp.tools.start_investigation import InvestigationServices, start_emr_investigation


def test_initial_triage_report_declares_scope_and_default_ec2_areas():
    report = DiagnosisReport.initial_triage(
        runtime="emr_ec2",
        root_cause_category="S3_ACCESS_DENIED",
        root_cause_confidence=0.86,
    )

    assert report.title == "Harrier Initial Diagnosis Report"
    assert report.phase == DiagnosisPhase.INITIAL_TRIAGE
    assert report.notice == INITIAL_TRIAGE_NOTICE
    assert report.final_root_cause_analysis is False
    assert report.most_suspicious_signal == "S3_ACCESS_DENIED"
    assert report.confidence == DiagnosisConfidence.HIGH
    assert [item.area for item in report.area_summaries] == [
        DiagnosisArea.INFRASTRUCTURE,
        DiagnosisArea.DATA,
        DiagnosisArea.SPARK_RUNTIME,
        DiagnosisArea.OBSERVABILITY,
        DiagnosisArea.CONFIGURATION,
    ]
    assert {item.status for item in report.area_summaries} == {DiagnosisStatus.UNKNOWN}


def test_initial_triage_report_includes_kubernetes_for_eks_runtime():
    report = DiagnosisReport.initial_triage(
        runtime="emr_eks",
        root_cause_category="EKS_POD_PENDING",
        root_cause_confidence=0.72,
    )

    assert report.confidence == DiagnosisConfidence.MEDIUM_HIGH
    assert [item.area for item in report.area_summaries] == [
        DiagnosisArea.INFRASTRUCTURE,
        DiagnosisArea.DATA,
        DiagnosisArea.KUBERNETES,
        DiagnosisArea.SPARK_RUNTIME,
        DiagnosisArea.OBSERVABILITY,
        DiagnosisArea.CONFIGURATION,
    ]


def test_unknown_root_cause_does_not_claim_a_suspicious_signal():
    report = DiagnosisReport.initial_triage(
        runtime="emr_serverless",
        root_cause_category="UNKNOWN",
        root_cause_confidence=0.1,
    )

    assert report.most_suspicious_signal is None
    assert report.confidence == DiagnosisConfidence.LOW


def test_start_investigation_stores_initial_diagnosis_report():
    store = MemoryInvestigationStore()
    response = start_emr_investigation(
        {
            "account_id": "111122223333",
            "region": "ap-southeast-2",
            "cluster_id": "j-XXXXXXXXXXXXX",
            "job_state": "running",
        },
        services=InvestigationServices(
            store=store,
            investigation_id_factory=lambda: "inv-diagnosis-slice-32",
        ),
    )

    assert response.diagnosis_report is not None
    assert response.diagnosis_report.phase == DiagnosisPhase.INITIAL_TRIAGE
    assert response.diagnosis_report.final_root_cause_analysis is False
    assert "initial triage checks" in response.diagnosis_report.notice

    stored = get_investigation_report(
        {"investigation_id": "inv-diagnosis-slice-32"},
        store=store,
    )

    assert stored.diagnosis_report is not None
    assert stored.diagnosis_report.phase == DiagnosisPhase.INITIAL_TRIAGE
    assert stored.diagnosis_report.area_summaries
