import io

import pytest
from botocore.exceptions import ClientError

from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.finding import Finding
from harrier_mcp.models.report import InvestigationReport
from harrier_mcp.storage.local import get_default_store, set_default_store
from harrier_mcp.storage.s3 import S3InvestigationStore


def test_s3_store_round_trips_report_between_instances():
    objects = {}
    writer = S3InvestigationStore(
        bucket="harrier-investigations",
        prefix="demo/investigations",
        s3_client=FakeS3Client(objects),
    )
    reader = S3InvestigationStore(
        bucket="harrier-investigations",
        prefix="demo/investigations",
        s3_client=FakeS3Client(objects),
    )

    writer.save_report(report())

    loaded = reader.get_report("inv-preview-001")

    assert loaded is not None
    assert loaded.investigation_id == "inv-preview-001"
    assert loaded.findings[0].category == "S3_ACCESS_DENIED"


def test_s3_store_missing_report_returns_none():
    store = S3InvestigationStore(
        bucket="harrier-investigations",
        s3_client=FakeS3Client({}),
    )

    assert store.get_report("missing") is None


def test_default_store_uses_s3_backend(monkeypatch):
    monkeypatch.setenv("HARRIER_STORAGE_BACKEND", "s3")
    monkeypatch.setenv("HARRIER_S3_STORE_BUCKET", "harrier-investigations")
    monkeypatch.setenv("HARRIER_S3_STORE_PREFIX", "demo")
    set_default_store(None)

    store = get_default_store()

    assert isinstance(store, S3InvestigationStore)
    assert store.bucket == "harrier-investigations"
    assert store.prefix == "demo"
    set_default_store(None)


def test_default_store_requires_bucket_for_s3_backend(monkeypatch):
    monkeypatch.setenv("HARRIER_STORAGE_BACKEND", "s3")
    monkeypatch.delenv("HARRIER_S3_STORE_BUCKET", raising=False)
    set_default_store(None)

    with pytest.raises(RuntimeError, match="HARRIER_S3_STORE_BUCKET"):
        get_default_store()

    set_default_store(None)


class FakeS3Client:
    def __init__(self, objects):
        self.objects = objects

    def put_object(self, **kwargs):
        self.objects[(kwargs["Bucket"], kwargs["Key"])] = kwargs["Body"]

    def get_object(self, **kwargs):
        key = (kwargs["Bucket"], kwargs["Key"])
        if key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": io.BytesIO(self.objects[key])}


def report() -> InvestigationReport:
    evidence = EvidenceItem(
        id="ev-log-001",
        source="executor_logs",
        severity="high",
        signal="AccessDenied while reading s3://demo-bucket/raw/events.csv",
        excerpt="AccessDenied while reading s3://demo-bucket/raw/events.csv",
        redacted=True,
        linked_finding="finding-001",
    )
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
        evidence=[evidence],
        findings=[
            Finding(
                finding_id="finding-001",
                category="S3_ACCESS_DENIED",
                severity="high",
                confidence=0.86,
                summary="S3 permissions prevent object access.",
                evidence_ids=[evidence.id],
                affected_component="s3",
            )
        ],
        recommendations=[],
    )
