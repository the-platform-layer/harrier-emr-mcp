import importlib.util
import json
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "archive_known_issue.py"
SPEC = importlib.util.spec_from_file_location("archive_known_issue", SCRIPT_PATH)
archive_known_issue = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(archive_known_issue)


def test_slugify_keeps_known_issue_filename_stable():
    assert archive_known_issue.slugify("Executor OOM: skewed join!") == "executor-oom-skewed-join"


def test_next_kb_id_uses_highest_existing_id():
    index = {"issues": [{"id": "KB-0002"}, {"id": "KB-0010"}]}
    assert archive_known_issue.next_kb_id(index) == "KB-0011"


def test_load_source_report_extracts_validation_fields(tmp_path):
    report = tmp_path / "report.json"
    report.write_text(
        json.dumps(
            {
                "scenario": "executor_oom",
                "investigation_id": "inv-123",
                "root_cause": {
                    "category": "EXECUTOR_OOM",
                    "confidence": 0.95,
                    "summary": "Executor memory exceeded container limit.",
                },
                "recommendations": [
                    {"title": "Increase executor memory"},
                    {"title": "Avoid collecting skewed partitions"},
                ],
            }
        )
    )

    parsed = archive_known_issue.load_source_report(report)

    assert parsed["scenario"] == "executor_oom"
    assert parsed["investigation_id"] == "inv-123"
    assert parsed["category"] == "EXECUTOR_OOM"
    assert parsed["confidence"] == 0.95
    assert parsed["recommendations"] == [
        "Increase executor memory",
        "Avoid collecting skewed partitions",
    ]


def test_source_report_label_keeps_external_reference_as_given():
    value = "/tmp/harrier-emr-demo-lab/.harrier-demo/validation/executor_oom.json"
    assert archive_known_issue.source_report_label(value) == value


def test_validate_index_rejects_missing_file(tmp_path):
    index = {
        "schema_version": 1,
        "issues": [
            {
                "id": "KB-0001",
                "title": "Missing file",
                "status": "draft",
                "category": "UNKNOWN",
                "file": "knowledgebase/issues/KB-0001-missing.md",
            }
        ],
    }

    errors = archive_known_issue.validate_index(index, repo_root=tmp_path)

    assert errors == ["KB-0001: file does not exist: knowledgebase/issues/KB-0001-missing.md"]


def test_validate_index_accepts_minimal_valid_entry(tmp_path):
    issue_file = tmp_path / "knowledgebase" / "issues" / "KB-0001-example.md"
    issue_file.parent.mkdir(parents=True)
    issue_file.write_text("# KB-0001: Example\n")
    index = {
        "schema_version": 1,
        "issues": [
            {
                "id": "KB-0001",
                "title": "Example",
                "status": "draft",
                "category": "UNKNOWN",
                "file": "knowledgebase/issues/KB-0001-example.md",
            }
        ],
    }

    assert archive_known_issue.validate_index(index, repo_root=tmp_path) == []
