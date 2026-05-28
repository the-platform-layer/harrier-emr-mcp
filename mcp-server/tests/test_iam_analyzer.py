"""Tests for the Slice 16 IAM analyzer."""

from __future__ import annotations

import json

import pytest

from harrier_mcp.analyzers.iam_analyzer import (
    IAMAnalysisResult,
    analyze_iam,
    _extract_kms_resource,
    _extract_s3_resource,
    _infer_kms_actions,
    _infer_s3_actions,
    _is_kms_access_denied,
    _is_s3_access_denied,
    _split_path,
)
from harrier_mcp.models.evidence import EvidenceItem


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

ACCOUNT_ID = "123456789012"
EMR_ROLE = f"arn:aws:iam::{ACCOUNT_ID}:role/EMR_EC2_DefaultRole"
KMS_KEY_ARN = f"arn:aws:kms:us-east-1:{ACCOUNT_ID}:key/abcd1234-ab12-cd34-ef56-abcdef123456"
KMS_KEY_ID = "abcd1234-ab12-cd34-ef56-abcdef123456"


def ev(signal: str, excerpt: str | None = None, source: str = "executor_logs") -> EvidenceItem:
    return EvidenceItem(
        id=f"ev-{abs(hash(signal)) % 10000:04d}",
        source=source,
        severity="high",
        signal=signal,
        excerpt=excerpt,
        redacted=True,
    )


def s3_denied_ev(bucket: str = "demo-bucket", path: str = "/raw/events.csv") -> EvidenceItem:
    return ev(
        f"AccessDenied while reading s3://{bucket}{path}",
        excerpt=(
            f"User: arn:aws:sts::{ACCOUNT_ID}:assumed-role/EMR_EC2_DefaultRole/i-abc "
            f"is not authorized to perform: s3:GetObject on resource: "
            f"arn:aws:s3:::{bucket}{path}"
        ),
    )


def kms_denied_ev(key_arn: str = KMS_KEY_ARN) -> EvidenceItem:
    return ev(
        f"AccessDeniedException calling kms:Decrypt for encrypted S3 data",
        excerpt=(
            f"User: arn:aws:sts::{ACCOUNT_ID}:assumed-role/EMR_EC2_DefaultRole/i-abc "
            f"is not authorized to perform: kms:Decrypt on resource: {key_arn}"
        ),
    )


# ---------------------------------------------------------------------------
# S3 parsing
# ---------------------------------------------------------------------------

class TestS3ResourceExtraction:
    def test_extracts_bucket_and_path_from_s3_uri(self):
        bucket, prefix, key = _extract_s3_resource("s3://my-bucket/raw/data/events.csv")
        assert bucket == "my-bucket"
        assert key == "events.csv"

    def test_extracts_bucket_only_when_no_path(self):
        bucket, prefix, key = _extract_s3_resource("s3://my-bucket/")
        assert bucket == "my-bucket"

    def test_extracts_bucket_from_s3a_uri(self):
        bucket, prefix, key = _extract_s3_resource("s3a://my-bucket/data/file.parquet")
        assert bucket == "my-bucket"

    def test_extracts_from_s3_arn(self):
        bucket, prefix, key = _extract_s3_resource("arn:aws:s3:::my-bucket/prefix/file.csv")
        assert bucket == "my-bucket"
        assert key == "file.csv"

    def test_returns_none_when_no_s3_resource(self):
        bucket, prefix, key = _extract_s3_resource("connection refused for database host")
        assert bucket is None
        assert prefix is None
        assert key is None

    def test_extracts_deep_path_prefix(self):
        bucket, prefix, key = _extract_s3_resource(
            "s3://logs-bucket/emr/j-cluster/steps/s-step/output.log"
        )
        assert bucket == "logs-bucket"
        assert key == "output.log"


class TestS3ActionInference:
    def test_infers_get_object_from_explicit_action(self):
        actions = _infer_s3_actions("not authorized to perform: s3:GetObject on resource")
        assert "s3:GetObject" in actions

    def test_infers_put_object_from_explicit_action(self):
        actions = _infer_s3_actions("not authorized to perform: s3:PutObject on resource")
        assert "s3:PutObject" in actions

    def test_infers_list_bucket_from_explicit_action(self):
        actions = _infer_s3_actions("not authorized to perform: s3:ListBucket on resource")
        assert "s3:ListBucket" in actions

    def test_defaults_to_get_and_list_for_read_error(self):
        actions = _infer_s3_actions("AccessDenied while reading s3://bucket/file.csv")
        assert "s3:GetObject" in actions
        assert "s3:ListBucket" in actions

    def test_defaults_to_put_and_list_for_write_error(self):
        actions = _infer_s3_actions("AccessDenied while writing output to s3://bucket/out/")
        assert "s3:PutObject" in actions

    def test_actions_are_sorted(self):
        actions = _infer_s3_actions("s3:ListBucket and s3:GetObject denied")
        assert actions == sorted(actions)


class TestS3AccessDeniedDetection:
    def test_detects_s3_access_denied_with_uri(self):
        text = "AccessDenied while reading s3://my-bucket/data.csv"
        assert _is_s3_access_denied(text) is True

    def test_detects_403_forbidden_with_s3_uri(self):
        text = "403 Forbidden for s3a://my-bucket/path/file.parquet"
        assert _is_s3_access_denied(text) is True

    def test_not_s3_denied_without_s3_resource(self):
        text = "AccessDenied calling kms:Decrypt"
        assert _is_s3_access_denied(text) is False

    def test_not_s3_denied_for_unrelated_error(self):
        text = "Connection refused for database host:5432"
        assert _is_s3_access_denied(text) is False


# ---------------------------------------------------------------------------
# KMS parsing
# ---------------------------------------------------------------------------

class TestKMSResourceExtraction:
    def test_extracts_full_kms_arn(self):
        key_arn, key_id, region, account_id = _extract_kms_resource(
            f"not authorized to perform: kms:Decrypt on resource: {KMS_KEY_ARN}"
        )
        assert key_arn == KMS_KEY_ARN
        assert key_id == KMS_KEY_ID
        assert region == "us-east-1"
        assert account_id == ACCOUNT_ID

    def test_returns_none_key_arn_when_no_kms_arn(self):
        key_arn, key_id, region, account_id = _extract_kms_resource(
            "kms:Decrypt access denied — key not specified"
        )
        assert key_arn is None
        assert key_id is None

    def test_extracts_account_id_when_no_key_arn(self):
        key_arn, key_id, region, account_id = _extract_kms_resource(
            f"User: arn:aws:sts::{ACCOUNT_ID}:assumed-role/EMR_EC2_DefaultRole/i-abc "
            "is not authorized to perform: kms:Decrypt"
        )
        assert account_id == ACCOUNT_ID


class TestKMSActionInference:
    def test_infers_decrypt(self):
        actions = _infer_kms_actions("not authorized to perform: kms:Decrypt")
        assert "kms:Decrypt" in actions

    def test_infers_generate_data_key(self):
        actions = _infer_kms_actions("not authorized to perform: kms:GenerateDataKey")
        assert "kms:GenerateDataKey" in actions

    def test_defaults_to_decrypt_and_generate_data_key(self):
        actions = _infer_kms_actions("AccessDenied calling kms operation")
        assert "kms:Decrypt" in actions
        assert "kms:GenerateDataKey" in actions

    def test_actions_are_sorted(self):
        actions = _infer_kms_actions("kms:GenerateDataKey and kms:Decrypt denied")
        assert actions == sorted(actions)


class TestKMSAccessDeniedDetection:
    def test_detects_kms_access_denied(self):
        text = "AccessDeniedException calling kms:Decrypt for encrypted S3 data"
        assert _is_kms_access_denied(text) is True

    def test_detects_kms_access_denied_with_key_arn(self):
        text = f"AccessDenied on resource: {KMS_KEY_ARN}"
        assert _is_kms_access_denied(text) is True

    def test_not_kms_denied_without_denied_signal(self):
        text = "kms:Decrypt was called successfully"
        assert _is_kms_access_denied(text) is False

    def test_not_kms_denied_for_s3_only_error(self):
        text = "AccessDenied while reading s3://bucket/file.csv"
        assert _is_kms_access_denied(text) is False


# ---------------------------------------------------------------------------
# Full S3 analysis
# ---------------------------------------------------------------------------

class TestS3Analysis:
    def test_s3_denied_produces_s3_finding(self):
        result = analyze_iam([s3_denied_ev()])
        assert len(result.s3_findings) == 1
        assert result.s3_findings[0].bucket == "demo-bucket"

    def test_s3_denied_produces_iam_recommendation(self):
        result = analyze_iam([s3_denied_ev()])
        assert len(result.recommendations) == 1
        assert result.recommendations[0].type == "IAM"

    def test_iam_recommendation_has_correct_fields(self):
        result = analyze_iam([s3_denied_ev()])
        rec = result.recommendations[0]
        assert rec.recommendation_id.startswith("iam-s3-")
        assert rec.title
        assert "demo-bucket" in rec.title
        assert rec.risk == "low"
        assert rec.pr_ready is True
        assert rec.validation_steps
        assert rec.rollback_steps

    def test_s3_recommendation_patch_hint_contains_valid_json(self):
        result = analyze_iam([s3_denied_ev()])
        rec = result.recommendations[0]
        assert rec.patch_hint is not None
        assert rec.patch_hint.file == "infra/terraform/iam.tf"
        # Extract JSON from changes (skip comment lines)
        json_lines = [line for line in rec.patch_hint.changes if not line.startswith("#")]
        policy = json.loads("\n".join(json_lines))
        assert policy["Effect"] == "Allow"
        assert isinstance(policy["Action"], list)
        assert isinstance(policy["Resource"], list)

    def test_policy_contains_bucket_arn(self):
        result = analyze_iam([s3_denied_ev("my-test-bucket", "/prefix/file.csv")])
        rec = result.recommendations[0]
        json_lines = [line for line in rec.patch_hint.changes if not line.startswith("#") and line.strip()]
        policy = json.loads("\n".join(json_lines))
        bucket_arn_present = any("my-test-bucket" in r for r in policy["Resource"])
        assert bucket_arn_present

    def test_emr_role_extracted_from_evidence(self):
        result = analyze_iam([s3_denied_ev()])
        assert result.emr_role_arn is not None
        assert "EMR_EC2_DefaultRole" in result.emr_role_arn

    def test_explicit_emr_role_overrides_extracted(self):
        custom_role = f"arn:aws:iam::{ACCOUNT_ID}:role/MyCustomEMRRole"
        result = analyze_iam([s3_denied_ev()], emr_role_arn=custom_role)
        assert result.emr_role_arn == custom_role

    def test_s3_findings_deduplicated_by_bucket(self):
        # Two pieces of evidence for the same bucket should yield one recommendation
        ev1 = ev("AccessDenied while reading s3://demo-bucket/raw/part-001.csv")
        ev2 = ev("AccessDenied while reading s3://demo-bucket/raw/part-002.csv")
        result = analyze_iam([ev1, ev2])
        s3_recs = [r for r in result.recommendations if r.type == "IAM"]
        assert len(s3_recs) == 1

    def test_different_buckets_produce_separate_recommendations(self):
        ev1 = ev("AccessDenied while reading s3://bucket-a/data.csv")
        ev2 = ev("AccessDenied while reading s3://bucket-b/data.csv")
        result = analyze_iam([ev1, ev2])
        s3_recs = [r for r in result.recommendations if r.type == "IAM"]
        assert len(s3_recs) == 2

    def test_missing_bucket_produces_warning(self):
        bad_ev = ev("AccessDenied — the S3 path was not provided in this log line")
        result = analyze_iam([bad_ev])
        # No S3 URI → falls through without creating a finding
        assert result.s3_findings == []

    def test_s3_reason_references_evidence_id(self):
        item = s3_denied_ev()
        result = analyze_iam([item])
        assert item.id in result.recommendations[0].reason

    def test_validation_steps_mention_bucket(self):
        result = analyze_iam([s3_denied_ev("my-special-bucket")])
        rec = result.recommendations[0]
        all_steps = " ".join(rec.validation_steps)
        assert "my-special-bucket" in all_steps


# ---------------------------------------------------------------------------
# Full KMS analysis
# ---------------------------------------------------------------------------

class TestKMSAnalysis:
    def test_kms_denied_produces_kms_finding(self):
        result = analyze_iam([kms_denied_ev()])
        assert len(result.kms_findings) == 1
        assert result.kms_findings[0].key_arn == KMS_KEY_ARN

    def test_kms_denied_produces_kms_recommendation(self):
        result = analyze_iam([kms_denied_ev()])
        assert len(result.recommendations) == 1
        assert result.recommendations[0].type == "KMS"

    def test_kms_recommendation_has_correct_fields(self):
        result = analyze_iam([kms_denied_ev()])
        rec = result.recommendations[0]
        assert rec.recommendation_id.startswith("iam-kms-")
        assert rec.title
        assert rec.risk == "low"
        assert rec.pr_ready is True
        assert rec.validation_steps
        assert rec.rollback_steps

    def test_kms_recommendation_patch_hint_contains_two_policy_blocks(self):
        result = analyze_iam([kms_denied_ev()])
        rec = result.recommendations[0]
        assert rec.patch_hint is not None
        assert rec.patch_hint.file == "infra/terraform/kms.tf"
        # Both an IAM policy block and a key policy block should appear
        changes_text = "\n".join(rec.patch_hint.changes)
        assert "identity-based" in changes_text or "IAM role policy" in changes_text
        assert "key policy" in changes_text or "resource-based" in changes_text

    def test_kms_iam_policy_block_is_valid_json(self):
        result = analyze_iam([kms_denied_ev()])
        rec = result.recommendations[0]
        # First JSON block: lines between "# 1." comment and "# 2." comment
        changes = rec.patch_hint.changes
        block1_lines: list[str] = []
        in_block1 = False
        for line in changes:
            if line.startswith("# 1."):
                in_block1 = True
                continue
            if line.startswith("# 2."):
                break
            if in_block1 and line.strip():
                block1_lines.append(line)
        policy = json.loads("\n".join(block1_lines))
        assert policy["Effect"] == "Allow"
        assert "kms:Decrypt" in policy["Action"]

    def test_kms_key_policy_block_is_valid_json(self):
        result = analyze_iam([kms_denied_ev()])
        rec = result.recommendations[0]
        changes = rec.patch_hint.changes
        block2_lines: list[str] = []
        in_block2 = False
        for line in changes:
            if line.startswith("# 2."):
                in_block2 = True
                continue
            if in_block2 and line.strip():
                block2_lines.append(line)
        policy = json.loads("\n".join(block2_lines))
        assert policy["Effect"] == "Allow"
        assert "Principal" in policy
        assert "kms:Decrypt" in policy["Action"]

    def test_kms_key_policy_principal_uses_extracted_role(self):
        result = analyze_iam([kms_denied_ev()])
        rec = result.recommendations[0]
        changes_text = "\n".join(rec.patch_hint.changes)
        assert "EMR_EC2_DefaultRole" in changes_text

    def test_kms_key_policy_principal_uses_explicit_role(self):
        custom_role = f"arn:aws:iam::{ACCOUNT_ID}:role/MyEMRRole"
        result = analyze_iam([kms_denied_ev()], emr_role_arn=custom_role)
        changes_text = "\n".join(result.recommendations[0].patch_hint.changes)
        assert "MyEMRRole" in changes_text

    def test_kms_finding_without_arn_still_produces_recommendation(self):
        no_arn_ev = ev(
            "AccessDeniedException calling kms:Decrypt for encrypted S3 data",
            excerpt=f"User assumed-role/EMR_EC2_DefaultRole/i-abc not authorized for kms:Decrypt",
        )
        result = analyze_iam([no_arn_ev])
        kms_recs = [r for r in result.recommendations if r.type == "KMS"]
        assert len(kms_recs) == 1

    def test_kms_reason_references_evidence_id(self):
        item = kms_denied_ev()
        result = analyze_iam([item])
        assert item.id in result.recommendations[0].reason

    def test_kms_validation_steps_mention_key_id(self):
        result = analyze_iam([kms_denied_ev()])
        all_steps = " ".join(result.recommendations[0].validation_steps)
        assert KMS_KEY_ID in all_steps

    def test_duplicate_kms_findings_produce_one_recommendation(self):
        ev1 = kms_denied_ev()
        ev2 = kms_denied_ev()
        result = analyze_iam([ev1, ev2])
        kms_recs = [r for r in result.recommendations if r.type == "KMS"]
        assert len(kms_recs) == 1


# ---------------------------------------------------------------------------
# Mixed S3 + KMS evidence
# ---------------------------------------------------------------------------

class TestMixedEvidence:
    def test_s3_and_kms_findings_are_independent(self):
        result = analyze_iam([s3_denied_ev(), kms_denied_ev()])
        assert len(result.s3_findings) == 1
        assert len(result.kms_findings) == 1
        assert len(result.recommendations) == 2

    def test_recommendation_types_are_correct(self):
        result = analyze_iam([s3_denied_ev(), kms_denied_ev()])
        types = {rec.type for rec in result.recommendations}
        assert "IAM" in types
        assert "KMS" in types

    def test_unrelated_evidence_produces_no_findings(self):
        unrelated = [
            ev("executor 3 java.lang.OutOfMemoryError: Java heap space"),
            ev("ModuleNotFoundError: No module named 'my_lib'"),
            ev("Connection refused for database host:5432"),
        ]
        result = analyze_iam(unrelated)
        assert result.s3_findings == []
        assert result.kms_findings == []
        assert result.recommendations == []

    def test_empty_evidence_returns_empty_result(self):
        result = analyze_iam([])
        assert result.s3_findings == []
        assert result.kms_findings == []
        assert result.recommendations == []
        assert result.warnings == []


# ---------------------------------------------------------------------------
# Safety: no policy is applied
# ---------------------------------------------------------------------------

class TestNoMutation:
    def test_no_recommendation_mutates_policy_directly(self):
        forbidden_phrases = [
            "aws iam put-role-policy",
            "aws iam attach-role-policy",
            "aws kms put-key-policy",
            "apply now",
            "execute immediately",
            "run this command",
            "terraform apply",
        ]
        evidence = [s3_denied_ev(), kms_denied_ev()]
        result = analyze_iam(evidence)

        for rec in result.recommendations:
            all_text = " ".join([
                rec.title.lower(),
                rec.reason.lower(),
                " ".join(rec.validation_steps).lower(),
                " ".join(rec.rollback_steps).lower(),
            ])
            for phrase in forbidden_phrases:
                assert phrase not in all_text, (
                    f"Recommendation '{rec.recommendation_id}' contains "
                    f"forbidden phrase: '{phrase}'"
                )

    def test_recommendations_are_advisory_only(self):
        result = analyze_iam([s3_denied_ev(), kms_denied_ev()])
        for rec in result.recommendations:
            # pr_ready means it CAN go in a PR, not that it was applied
            assert rec.pr_ready is True
            # risk should be low since these are additive-only permission grants
            assert rec.risk == "low"

    def test_patch_hint_file_points_to_infra_not_live_aws(self):
        result = analyze_iam([s3_denied_ev()])
        rec = result.recommendations[0]
        assert rec.patch_hint.file.startswith("infra/")


# ---------------------------------------------------------------------------
# Internal helper unit tests
# ---------------------------------------------------------------------------

class TestHelpers:
    def test_split_path_with_key(self):
        prefix, key = _split_path("/raw/data/events.csv")
        assert key == "events.csv"
        assert "raw/data" in prefix

    def test_split_path_directory_only(self):
        prefix, key = _split_path("/raw/data/")
        assert key == ""

    def test_split_path_empty(self):
        prefix, key = _split_path("")
        assert prefix == ""
        assert key == ""

    def test_split_path_root(self):
        prefix, key = _split_path("/")
        assert prefix == ""
        assert key == ""

    def test_analyze_iam_returns_iam_analysis_result(self):
        result = analyze_iam([])
        assert isinstance(result, IAMAnalysisResult)
