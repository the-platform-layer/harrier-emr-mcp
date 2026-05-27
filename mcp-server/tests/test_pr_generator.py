from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.finding import Finding
from harrier_mcp.models.recommendation import PatchHint, Recommendation
from harrier_mcp.models.report import InvestigationReport
from harrier_mcp.storage.local import MemoryInvestigationStore
from harrier_mcp.tools.prepare_pr import prepare_pr


def test_prepare_pr_dry_run_returns_complete_preview():
    store = MemoryInvestigationStore()
    store.save_report(report())

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {
                "provider": "github",
                "owner": "the-platform-layer",
                "name": "demo-pipelines",
                "base_branch": "main",
            },
            "dry_run": True,
        },
        store=store,
    )

    assert result.status == "prepared"
    assert result.branch == "harrier/inv-preview-001"
    assert "docs/harrier/inv-preview-001.md" in result.files_to_change
    assert "infra/terraform/iam.tf" in result.files_to_change
    assert result.diff_summary
    assert result.pr_title == "chore: add Harrier investigation for S3_ACCESS_DENIED"
    assert "finding-001-rec-001" in result.pr_body
    assert "ev-log-001" in result.pr_body
    assert "Validation" in result.pr_body
    assert "Rollback" in result.pr_body
    assert "No branch, commit, pull request" in result.pr_body


def test_prepare_pr_filters_requested_recommendation_ids():
    store = MemoryInvestigationStore()
    store.save_report(
        report(
            recommendations=[
                recommendation("finding-001-rec-001", "infra/terraform/iam.tf"),
                recommendation("finding-001-rec-002", "conf/spark-defaults.conf"),
            ]
        )
    )

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {"owner": "acme", "name": "jobs"},
            "recommendation_ids": ["finding-001-rec-002"],
        },
        store=store,
    )

    assert result.status == "prepared"
    assert "conf/spark-defaults.conf" in result.files_to_change
    assert "infra/terraform/iam.tf" not in result.files_to_change
    assert "finding-001-rec-002" in result.pr_body
    assert "finding-001-rec-001" not in result.pr_body


def test_prepare_pr_redacts_plaintext_secrets():
    store = MemoryInvestigationStore()
    store.save_report(
        report(
            evidence=[
                EvidenceItem(
                    id="ev-secret-001",
                    source="executor_logs",
                    severity="high",
                    signal="password=hunter2 token=abc123 AKIA1234567890ABCDEF",
                    excerpt="password=hunter2 token=abc123 AKIA1234567890ABCDEF",
                    redacted=False,
                    linked_finding="finding-001",
                )
            ],
            recommendations=[
                Recommendation(
                    recommendation_id="finding-001-rec-001",
                    type="CODE",
                    title="Remove credential from job config",
                    reason="The config contains password=hunter2 and token=abc123.",
                    risk="low",
                    pr_ready=True,
                    validation_steps=["Verify token=abc123 is not present in the generated diff."],
                    rollback_steps=["Revert if the app cannot load credentials from Secrets Manager."],
                    patch_hint=PatchHint(
                        file="jobs/config.py",
                        changes=["Replace password=hunter2 with a secret reference."],
                    ),
                )
            ],
        )
    )

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {"owner": "acme", "name": "jobs"},
        },
        store=store,
    )

    rendered = "\n".join(
        [
            result.pr_body or "",
            result.pr_title or "",
            " ".join(result.files_to_change),
            " ".join(f"{item.file} {item.change}" for item in result.diff_summary),
        ]
    )
    assert "hunter2" not in rendered
    assert "abc123" not in rendered
    assert "AKIA1234567890ABCDEF" not in rendered
    assert "[REDACTED]" in rendered


def test_prepare_pr_blocks_missing_requested_recommendation_id():
    store = MemoryInvestigationStore()
    store.save_report(report())

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {"owner": "acme", "name": "jobs"},
            "recommendation_ids": ["finding-001-rec-999"],
        },
        store=store,
    )

    assert result.status == "blocked"
    assert "finding-001-rec-999" in result.reason


def test_prepare_pr_blocks_missing_report():
    result = prepare_pr(
        {
            "investigation_id": "missing",
            "repo": {"owner": "acme", "name": "jobs"},
        },
        store=MemoryInvestigationStore(),
    )

    assert result.status == "blocked"
    assert "not found" in result.reason


def test_prepare_pr_blocks_non_dry_run_without_github_api_call():
    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {"owner": "acme", "name": "jobs"},
            "dry_run": False,
        },
        store=MemoryInvestigationStore(),
    )

    assert result.status == "blocked"
    assert "disabled" in result.reason


def report(
    *,
    evidence: list[EvidenceItem] | None = None,
    recommendations: list[Recommendation] | None = None,
) -> InvestigationReport:
    evidence = evidence or [
        EvidenceItem(
            id="ev-log-001",
            source="executor_logs",
            severity="high",
            signal="AccessDenied while reading s3://demo-bucket/raw/events.csv",
            excerpt="AccessDenied while reading s3://demo-bucket/raw/events.csv",
            redacted=True,
            linked_finding="finding-001",
        )
    ]
    recommendations = recommendations or [recommendation("finding-001-rec-001", "infra/terraform/iam.tf")]
    return InvestigationReport(
        investigation_id="inv-preview-001",
        executive_summary="Harrier identified S3_ACCESS_DENIED with 86% confidence.",
        technical_summary="Primary finding: S3 permissions prevent object access.",
        root_cause={
            "category": "S3_ACCESS_DENIED",
            "summary": "S3 permissions prevent object access.",
            "confidence": 0.86,
            "affected_component": "s3",
        },
        evidence=evidence,
        findings=[
            Finding(
                finding_id="finding-001",
                category="S3_ACCESS_DENIED",
                severity="high",
                confidence=0.86,
                summary="S3 permissions prevent object access.",
                evidence_ids=[item.id for item in evidence],
                affected_component="s3",
            )
        ],
        recommendations=recommendations,
    )


def recommendation(recommendation_id: str, file: str) -> Recommendation:
    return Recommendation(
        recommendation_id=recommendation_id,
        type="IAM" if "iam" in file else "SPARK_CONFIG",
        title="Grant scoped access",
        reason="S3 access requires a scoped policy update. Supporting evidence: ev-log-001.",
        risk="low",
        pr_ready=True,
        validation_steps=["Re-run the failing step and confirm S3 access succeeds."],
        rollback_steps=["Remove the new policy statement if it grants unintended access."],
        patch_hint=PatchHint(
            file=file,
            changes=["Add a scoped, least-privilege change for the selected recommendation."],
        ),
    )
