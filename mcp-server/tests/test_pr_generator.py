from harrier_mcp.config import HarrierConfig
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


def test_prepare_pr_accepts_branch_alias_for_base_branch():
    store = MemoryInvestigationStore()
    store.save_report(report())

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {"owner": "acme", "name": "jobs", "branch": "release"},
        },
        store=store,
    )

    assert result.status == "prepared"
    assert "- Base branch: `release`" in result.pr_body


def test_prepare_pr_redacts_plaintext_secrets():
    aws_example_key = "AKIA" + "IOSFODNN7EXAMPLE"
    store = MemoryInvestigationStore()
    store.save_report(
        report(
            evidence=[
                EvidenceItem(
                    id="ev-secret-001",
                    source="executor_logs",
                    severity="high",
                    signal=f"password=example-password token=example-token {aws_example_key}",
                    excerpt=f"password=example-password token=example-token {aws_example_key}",
                    redacted=False,
                    linked_finding="finding-001",
                )
            ],
            recommendations=[
                Recommendation(
                    recommendation_id="finding-001-rec-001",
                    type="CODE",
                    title="Remove credential from job config",
                    reason="The config contains password=example-password and token=example-token.",
                    risk="low",
                    pr_ready=True,
                    validation_steps=["Verify token=example-token is not present in the generated diff."],
                    rollback_steps=["Revert if the app cannot load credentials from Secrets Manager."],
                    patch_hint=PatchHint(
                        file="jobs/config.py",
                        changes=["Replace password=example-password with a secret reference."],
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
    assert "example-password" not in rendered
    assert "example-token" not in rendered
    assert aws_example_key not in rendered
    assert "[REDACTED]" in rendered


def test_prepare_pr_preview_supports_dag_recommendations():
    store = MemoryInvestigationStore()
    store.save_report(
        report(
            recommendations=[
                Recommendation(
                    recommendation_id="finding-001-rec-dag",
                    type="DAG",
                    title="Limit concurrent EMR submissions from Airflow",
                    reason="Concurrent DAG runs are saturating the EMR cluster.",
                    risk="low",
                    pr_ready=True,
                    validation_steps=["Trigger two test DAG runs and confirm one queues."],
                    rollback_steps=["Revert max_active_runs if throughput is too low."],
                    patch_hint=PatchHint(
                        file="dags/orders_etl.py",
                        changes=[
                            "Set max_active_runs=1 for the EMR DAG.",
                            "Attach cluster_id and step_id to the Harrier context artifact.",
                        ],
                    ),
                )
            ],
        )
    )

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {"owner": "acme", "name": "airflow-dags"},
        },
        store=store,
    )

    assert result.status == "prepared"
    assert "dags/orders_etl.py" in result.files_to_change
    assert "Type: `DAG`" in result.pr_body
    assert any(
        item.file == "dags/orders_etl.py" and "max_active_runs" in item.change
        for item in result.diff_summary
    )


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
    store = MemoryInvestigationStore()
    store.save_report(report())

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {"owner": "acme", "name": "jobs"},
            "dry_run": False,
        },
        store=store,
    )

    assert result.status == "blocked"
    assert "allow_pr_creation=true" in result.reason


def test_prepare_pr_blocks_non_dry_run_when_server_config_disables_creation():
    store = MemoryInvestigationStore()
    store.save_report(report())

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {"owner": "acme", "name": "jobs"},
            "dry_run": False,
            "allow_pr_creation": True,
        },
        store=store,
        config=HarrierConfig(
            allow_pr_creation=False,
            pr_repo_allowlist=["acme/jobs"],
        ),
    )

    assert result.status == "blocked"
    assert "disabled by server configuration" in result.reason


def test_prepare_pr_blocks_non_allowlisted_repository():
    store = MemoryInvestigationStore()
    store.save_report(report())

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {"owner": "evil", "name": "jobs"},
            "dry_run": False,
            "allow_pr_creation": True,
        },
        store=store,
        config=HarrierConfig(
            allow_pr_creation=True,
            pr_repo_allowlist=["acme/jobs"],
        ),
    )

    assert result.status == "blocked"
    assert "not in HARRIER_PR_REPO_ALLOWLIST" in result.reason


def test_prepare_pr_creates_github_pr_with_mocked_client():
    store = MemoryInvestigationStore()
    store.save_report(report())
    client = MockGitHubClient()

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {
                "provider": "github",
                "owner": "acme",
                "name": "jobs",
                "base_branch": "main",
            },
            "dry_run": False,
            "allow_pr_creation": True,
        },
        store=store,
        config=HarrierConfig(
            allow_pr_creation=True,
            pr_repo_allowlist=["acme/jobs"],
        ),
        github_client=client,
    )

    assert result.status == "created"
    assert result.pr_url == "https://github.com/acme/jobs/pull/42"
    assert result.branch == "harrier/inv-preview-001"
    assert result.files_to_change == [
        "docs/harrier/inv-preview-001.md",
        "docs/harrier/inv-preview-001-patch-plan.md",
    ]
    assert client.calls[0] == ("get_branch_sha", "acme/jobs", "main")
    assert client.calls[1] == ("create_branch", "acme/jobs", "harrier/inv-preview-001", "base-sha")
    assert client.calls[-1] == (
        "create_pull_request",
        "acme/jobs",
        "chore: add Harrier investigation for S3_ACCESS_DENIED",
        "harrier/inv-preview-001",
        "main",
    )
    assert all(call[0] != "merge_pull_request" for call in client.calls)
    assert "does not merge PRs" in result.pr_body

    put_calls = [call for call in client.calls if call[0] == "put_file"]
    assert [call[2] for call in put_calls] == [
        "docs/harrier/inv-preview-001.md",
        "docs/harrier/inv-preview-001-patch-plan.md",
    ]
    assert all("hunter2" not in call[3] for call in put_calls)


def test_prepare_pr_updates_existing_report_file_when_present():
    store = MemoryInvestigationStore()
    store.save_report(report())
    client = MockGitHubClient(existing_files={"docs/harrier/inv-preview-001.md": "existing-sha"})

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {"owner": "acme", "name": "jobs"},
            "dry_run": False,
            "allow_pr_creation": True,
            "recommendation_ids": [],
        },
        store=store,
        config=HarrierConfig(
            allow_pr_creation=True,
            pr_repo_allowlist=["ACME/JOBS"],
        ),
        github_client=client,
    )

    assert result.status == "created"
    report_put = [call for call in client.calls if call[0] == "put_file"][0]
    assert report_put[-1] == "existing-sha"


def test_prepare_pr_created_files_redact_plaintext_secrets():
    aws_example_key = "AKIA" + "IOSFODNN7EXAMPLE"
    store = MemoryInvestigationStore()
    store.save_report(
        report(
            evidence=[
                EvidenceItem(
                    id="ev-secret-001",
                    source="driver_logs",
                    severity="high",
                    signal=f"password=example-password token=example-token {aws_example_key}",
                    excerpt=f"password=example-password token=example-token {aws_example_key}",
                    redacted=False,
                    linked_finding="finding-001",
                )
            ],
            recommendations=[
                Recommendation(
                    recommendation_id="finding-001-rec-001",
                    type="CODE",
                    title="Move secret to Secrets Manager",
                    reason="Config includes password=example-password and token=example-token.",
                    risk="low",
                    pr_ready=True,
                    validation_steps=["Confirm token=example-token is not committed."],
                    rollback_steps=["Revert the generated report if needed."],
                    patch_hint=PatchHint(
                        file="jobs/config.py",
                        changes=["Remove password=example-password from the code path."],
                    ),
                )
            ],
        )
    )
    client = MockGitHubClient()

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {"owner": "acme", "name": "jobs"},
            "dry_run": False,
            "allow_pr_creation": True,
        },
        store=store,
        config=HarrierConfig(
            allow_pr_creation=True,
            pr_repo_allowlist=["acme/jobs"],
        ),
        github_client=client,
    )

    rendered = "\n".join(
        [result.pr_body or "", *[call[3] for call in client.calls if call[0] == "put_file"]]
    )
    assert "example-password" not in rendered
    assert "example-token" not in rendered
    assert aws_example_key not in rendered
    assert "[REDACTED]" in rendered


def test_prepare_pr_created_patch_plan_includes_dag_guidance():
    store = MemoryInvestigationStore()
    store.save_report(
        report(
            recommendations=[
                Recommendation(
                    recommendation_id="finding-001-rec-dag",
                    type="DAG",
                    title="Add S3 input sensor before EMR submit",
                    reason="The DAG submitted EMR before upstream S3 data was present.",
                    risk="low",
                    pr_ready=True,
                    validation_steps=["Trigger the DAG with a missing test prefix."],
                    rollback_steps=["Remove the sensor if late-arriving data should submit anyway."],
                    patch_hint=PatchHint(
                        file="dags/orders_etl.py",
                        changes=["Add an S3 sensor before the EMR submit task."],
                    ),
                )
            ],
        )
    )
    client = MockGitHubClient()

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {"owner": "acme", "name": "airflow-dags"},
            "dry_run": False,
            "allow_pr_creation": True,
        },
        store=store,
        config=HarrierConfig(
            allow_pr_creation=True,
            pr_repo_allowlist=["acme/airflow-dags"],
        ),
        github_client=client,
    )

    assert result.status == "created"
    patch_plan = [
        call[3]
        for call in client.calls
        if call[0] == "put_file" and call[2].endswith("-patch-plan.md")
    ][0]
    assert "Airflow/MWAA DAG guidance" in patch_plan
    assert "Add an S3 sensor before the EMR submit task." in patch_plan
    assert "cluster_id, step_id, and application_id" in patch_plan


def test_prepare_pr_applies_demo_lab_executor_oom_code_patch():
    store = MemoryInvestigationStore()
    store.save_report(
        report(
            root_cause_category="EXECUTOR_OOM",
            recommendations=[
                Recommendation(
                    recommendation_id="finding-001-rec-001",
                    type="SPARK_CONFIG",
                    title="Increase executor memory and memory overhead",
                    reason="Executor OOM requires more executor memory and memory overhead.",
                    risk="low",
                    pr_ready=True,
                    validation_steps=["Re-run the failed Spark application."],
                    rollback_steps=["Restore the previous executor memory defaults."],
                    patch_hint=PatchHint(
                        file="conf/spark-defaults.conf",
                        changes=[
                            "spark.executor.memory=4g",
                            "spark.executor.memoryOverhead=1024",
                        ],
                    ),
                )
            ],
        )
    )
    client = MockGitHubClient(
        file_contents={
            "scripts/submit_step.sh": """case "$scenario" in
  executor_oom)
    expected_outcome="failed"
    executor_instances="${EXECUTOR_INSTANCES:-2}"
    executor_memory="${EXECUTOR_MEMORY:-1g}"
    executor_memory_overhead="${EXECUTOR_MEMORY_OVERHEAD:-384}"
    executor_cores="${EXECUTOR_CORES:-1}"
    ;;
  happy_path)
    expected_outcome="success"
    ;;
esac
"""
        }
    )

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {
                "owner": "the-platform-layer",
                "name": "harrier-emr-demo-lab",
                "base_branch": "main",
            },
            "dry_run": False,
            "allow_pr_creation": True,
        },
        store=store,
        config=HarrierConfig(
            allow_pr_creation=True,
            pr_repo_allowlist=["the-platform-layer/harrier-emr-demo-lab"],
        ),
        github_client=client,
    )

    assert result.status == "created"
    assert "scripts/submit_step.sh" in result.files_to_change
    submitter_update = [
        call for call in client.calls if call[0] == "put_file" and call[2] == "scripts/submit_step.sh"
    ][0]
    assert 'executor_memory="${EXECUTOR_MEMORY:-4g}"' in submitter_update[3]
    assert 'executor_memory_overhead="${EXECUTOR_MEMORY_OVERHEAD:-1024}"' in submitter_update[3]
    assert 'executor_memory="${EXECUTOR_MEMORY:-1g}"' not in submitter_update[3]
    assert any(
        item.file == "scripts/submit_step.sh" and "executor OOM" in item.change
        for item in result.diff_summary
    )


def test_prepare_pr_preview_lists_demo_lab_executor_oom_code_patch():
    store = MemoryInvestigationStore()
    store.save_report(
        report(
            root_cause_category="EXECUTOR_OOM",
            recommendations=[
                Recommendation(
                    recommendation_id="finding-001-rec-001",
                    type="SPARK_CONFIG",
                    title="Increase executor memory and memory overhead",
                    reason="Executor OOM requires more executor memory and memory overhead.",
                    risk="low",
                    pr_ready=True,
                    validation_steps=["Re-run the failed Spark application."],
                    rollback_steps=["Restore the previous executor memory defaults."],
                    patch_hint=PatchHint(
                        file="conf/spark-defaults.conf",
                        changes=[
                            "spark.executor.memory=4g",
                            "spark.executor.memoryOverhead=1024",
                        ],
                    ),
                )
            ],
        )
    )

    result = prepare_pr(
        {
            "investigation_id": "inv-preview-001",
            "repo": {
                "owner": "the-platform-layer",
                "name": "harrier-emr-demo-lab",
                "base_branch": "main",
            },
            "dry_run": True,
        },
        store=store,
    )

    assert result.status == "prepared"
    assert "scripts/submit_step.sh" in result.files_to_change


def report(
    *,
    evidence: list[EvidenceItem] | None = None,
    recommendations: list[Recommendation] | None = None,
    root_cause_category: str = "S3_ACCESS_DENIED",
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
            "category": root_cause_category,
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


class MockGitHubClient:
    def __init__(
        self,
        existing_files: dict[str, str] | None = None,
        file_contents: dict[str, str] | None = None,
    ):
        self.existing_files = existing_files or {}
        self.file_contents = file_contents or {}
        self.calls = []

    def get_branch_sha(self, repo, branch):
        self.calls.append(("get_branch_sha", f"{repo.owner}/{repo.name}", branch))
        return "base-sha"

    def create_branch(self, repo, branch, sha):
        self.calls.append(("create_branch", f"{repo.owner}/{repo.name}", branch, sha))

    def get_file_sha(self, repo, path, branch):
        self.calls.append(("get_file_sha", f"{repo.owner}/{repo.name}", path, branch))
        return self.existing_files.get(path)

    def get_file_content(self, owner, repo, path, ref="main"):
        self.calls.append(("get_file_content", f"{owner}/{repo}", path, ref))
        return self.file_contents.get(path)

    def put_file(self, repo, path, content, message, branch, sha=None):
        self.calls.append(("put_file", f"{repo.owner}/{repo.name}", path, content, branch, sha))

    def create_pull_request(self, repo, title, body, head, base):
        self.calls.append(("create_pull_request", f"{repo.owner}/{repo.name}", title, head, base))
        return f"https://github.com/{repo.owner}/{repo.name}/pull/42"
