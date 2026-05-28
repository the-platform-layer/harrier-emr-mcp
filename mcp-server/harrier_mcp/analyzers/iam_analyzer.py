"""IAM/KMS analyzer for Harrier EMR investigations.

Parses S3 AccessDenied and KMS AccessDenied evidence from EMR log collectors,
extracts bucket/prefix/key/ARN details, infers the likely EMR role, and
generates least-privilege IAM and KMS policy recommendation JSON.

This analyzer is advisory only — it never applies or modifies any policy.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Literal

from pydantic import BaseModel, Field

from harrier_mcp.models.evidence import EvidenceItem
from harrier_mcp.models.recommendation import PatchHint, Recommendation


# ---------------------------------------------------------------------------
# Regex patterns for evidence extraction
# ---------------------------------------------------------------------------

# s3://bucket-name/optional/prefix/key.csv
_S3_URI_RE = re.compile(r"s3[an]?://([a-z0-9][a-z0-9.\-]{1,61}[a-z0-9])(/[^\s\"']*)?")

# arn:aws:s3:::bucket-name or arn:aws:s3:::bucket-name/prefix
_S3_ARN_RE = re.compile(r"arn:aws:s3:::([a-z0-9][a-z0-9.\-]{1,61}[a-z0-9])(/[^\s\"']*)?")

# arn:aws:kms:region:account-id:key/key-id
_KMS_ARN_RE = re.compile(
    r"arn:aws:kms:([\w-]+):(\d{12}):key/([\w-]+)"
)

# arn:aws:iam::account:role/role-name  (identity-based)
_IAM_ROLE_ARN_RE = re.compile(r"arn:aws:iam::(\d{12}):role/([\w+=,.@/-]+)")

# assumed-role/ROLE_NAME/session   (from STS session ARN in error messages)
_ASSUMED_ROLE_RE = re.compile(r"assumed-role/([\w+=,.@-]+)/")

# AWS account ID standalone
_ACCOUNT_ID_RE = re.compile(r"\b(\d{12})\b")

# S3 action keywords in error text
_S3_ACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\bPutObject\b"), "s3:PutObject"),
    (re.compile(r"(?i)\bGetObject\b"), "s3:GetObject"),
    (re.compile(r"(?i)\bListBucket\b"), "s3:ListBucket"),
    (re.compile(r"(?i)\bDeleteObject\b"), "s3:DeleteObject"),
    (re.compile(r"(?i)\bGetBucketLocation\b"), "s3:GetBucketLocation"),
    (re.compile(r"(?i)\bCopyObject\b"), "s3:CopyObject"),
)

# KMS action keywords in error text
_KMS_ACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\bDecrypt\b"), "kms:Decrypt"),
    (re.compile(r"(?i)\bGenerateDataKey\b"), "kms:GenerateDataKey"),
    (re.compile(r"(?i)\bEncrypt\b"), "kms:Encrypt"),
    (re.compile(r"(?i)\bDescribeKey\b"), "kms:DescribeKey"),
    (re.compile(r"(?i)\bReEncrypt\b"), "kms:ReEncrypt*"),
)

# Signals that definitely indicate a write rather than a read
_WRITE_SIGNALS = re.compile(r"(?i)(write|put|upload|save|output|sink|overwrite)")

# Signals from the finding categories we handle
_S3_ACCESS_DENIED_SIGNAL = re.compile(r"(?i)(access.?denied|403 forbidden|not authorized)")
_KMS_ACCESS_DENIED_SIGNAL = re.compile(r"(?i)(kms|kms:decrypt|kms key)")


# ---------------------------------------------------------------------------
# Result models
# ---------------------------------------------------------------------------

IAMWarningCode = Literal["NO_BUCKET_EXTRACTED", "NO_KEY_EXTRACTED", "PARSE_ERROR"]


class IAMWarning(BaseModel):
    code: IAMWarningCode
    message: str
    evidence_id: str | None = None
    recoverable: bool = True


class S3AccessFinding(BaseModel):
    evidence_id: str
    bucket: str
    prefix: str | None = None
    key: str | None = None
    resource_arn: str
    inferred_actions: list[str] = Field(default_factory=list)
    emr_role_arn: str | None = None
    account_id: str | None = None


class KMSAccessFinding(BaseModel):
    evidence_id: str
    key_arn: str | None = None
    key_id: str | None = None
    region: str | None = None
    account_id: str | None = None
    inferred_actions: list[str] = Field(default_factory=list)
    emr_role_arn: str | None = None


class IAMAnalysisResult(BaseModel):
    emr_role_arn: str | None = None
    s3_findings: list[S3AccessFinding] = Field(default_factory=list)
    kms_findings: list[KMSAccessFinding] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    warnings: list[IAMWarning] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def analyze_iam(
    evidence: list[EvidenceItem],
    emr_role_arn: str | None = None,
) -> IAMAnalysisResult:
    """Parse S3 and KMS AccessDenied evidence and return advisory recommendations.

    Never applies or modifies any IAM policy or KMS key policy.
    """
    result = IAMAnalysisResult()

    # Resolve the EMR role from the explicit argument or extract from evidence
    result.emr_role_arn = emr_role_arn or _extract_emr_role_from_evidence(evidence)

    for item in evidence:
        text = _evidence_text(item)
        is_s3_denied = _is_s3_access_denied(text)
        is_kms_denied = _is_kms_access_denied(text)

        if is_kms_denied:
            _process_kms_finding(item, text, result)
        elif is_s3_denied:
            _process_s3_finding(item, text, result)

    # Build recommendations from the collected findings
    _build_s3_recommendations(result)
    _build_kms_recommendations(result)

    return result


# ---------------------------------------------------------------------------
# Finding processors
# ---------------------------------------------------------------------------

def _process_s3_finding(item: EvidenceItem, text: str, result: IAMAnalysisResult) -> None:
    bucket, prefix, key = _extract_s3_resource(text)
    if not bucket:
        result.warnings.append(
            IAMWarning(
                code="NO_BUCKET_EXTRACTED",
                message=f"S3 AccessDenied evidence did not contain a parseable bucket name.",
                evidence_id=item.id,
            )
        )
        return

    resource_arn = _s3_resource_arn(bucket, prefix)
    actions = _infer_s3_actions(text)
    account_id = _extract_account_id(text)
    role_arn = result.emr_role_arn or _extract_role_arn(text)

    result.s3_findings.append(
        S3AccessFinding(
            evidence_id=item.id,
            bucket=bucket,
            prefix=prefix,
            key=key,
            resource_arn=resource_arn,
            inferred_actions=actions,
            emr_role_arn=role_arn,
            account_id=account_id,
        )
    )


def _process_kms_finding(item: EvidenceItem, text: str, result: IAMAnalysisResult) -> None:
    key_arn, key_id, region, account_id = _extract_kms_resource(text)
    actions = _infer_kms_actions(text)
    role_arn = result.emr_role_arn or _extract_role_arn(text)

    result.kms_findings.append(
        KMSAccessFinding(
            evidence_id=item.id,
            key_arn=key_arn,
            key_id=key_id,
            region=region,
            account_id=account_id,
            inferred_actions=actions,
            emr_role_arn=role_arn,
        )
    )


# ---------------------------------------------------------------------------
# Recommendation builders
# ---------------------------------------------------------------------------

def _build_s3_recommendations(result: IAMAnalysisResult) -> None:
    # Deduplicate by (bucket, actions) so one bucket with multiple evidence
    # items produces a single recommendation.
    seen: set[str] = set()

    for index, finding in enumerate(result.s3_findings, start=1):
        dedup_key = f"{finding.bucket}:{','.join(sorted(finding.inferred_actions))}"
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        policy = _s3_policy_statement(finding)
        role_note = (
            f"Add this statement to the policy attached to `{finding.emr_role_arn}`."
            if finding.emr_role_arn
            else "Add this statement to the EMR EC2 instance profile policy."
        )
        policy_json = json.dumps(policy, indent=4)

        result.recommendations.append(
            Recommendation(
                recommendation_id=f"iam-s3-{index:03d}",
                type="IAM",
                title=f"Grant least-privilege S3 access to s3://{finding.bucket}",
                reason=(
                    f"An S3 AccessDenied error was raised for bucket `{finding.bucket}`. "
                    f"The EMR job needs `{', '.join(finding.inferred_actions)}` on this bucket "
                    f"and prefix. {role_note} Evidence: {finding.evidence_id}."
                ),
                risk="low",
                pr_ready=True,
                validation_steps=[
                    f"Re-run the failing EMR step and confirm no S3 AccessDenied errors.",
                    f"Run `aws s3 ls s3://{finding.bucket}/{(finding.prefix or '').lstrip('/')}` "
                    "from the EMR primary node to verify access.",
                    "Check AWS CloudTrail for s3:GetObject or s3:ListBucket deny events "
                    f"on {finding.bucket} to confirm the fix is complete.",
                ],
                rollback_steps=[
                    "Remove the added S3 statement from the instance profile policy "
                    "if it grants unintended access to other resources.",
                    "Scope the Resource to the specific bucket and prefix rather than "
                    "a wildcard if the original grant was too broad.",
                ],
                patch_hint=PatchHint(
                    file="infra/terraform/iam.tf",
                    changes=[
                        "# Add to the EMR EC2 instance profile inline policy:",
                        *policy_json.splitlines(),
                    ],
                ),
            )
        )


def _build_kms_recommendations(result: IAMAnalysisResult) -> None:
    seen: set[str] = set()

    for index, finding in enumerate(result.kms_findings, start=1):
        dedup_key = finding.key_arn or finding.key_id or f"kms-{index}"
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        iam_statement = _kms_iam_policy_statement(finding)
        key_policy_statement = _kms_key_policy_statement(finding)
        iam_json = json.dumps(iam_statement, indent=4)
        key_policy_json = json.dumps(key_policy_statement, indent=4)

        key_ref = finding.key_arn or finding.key_id or "the KMS key"
        role_note = (
            f"Grant `{finding.emr_role_arn}` access in both the key policy and the IAM role policy."
            if finding.emr_role_arn
            else "Grant the EMR EC2 instance profile access in both the key policy and the IAM role policy."
        )

        result.recommendations.append(
            Recommendation(
                recommendation_id=f"iam-kms-{index:03d}",
                type="KMS",
                title=f"Grant kms:Decrypt and kms:GenerateDataKey for {key_ref}",
                reason=(
                    f"A KMS AccessDenied error was raised for {key_ref}. "
                    f"The EMR job needs `{', '.join(finding.inferred_actions)}` to read or write "
                    f"encrypted S3 data. {role_note} Evidence: {finding.evidence_id}."
                ),
                risk="low",
                pr_ready=True,
                validation_steps=[
                    "Re-run the failing EMR step and confirm no KMS AccessDenied errors.",
                    f"Run `aws kms describe-key --key-id {finding.key_id or '<key-id>'}` "
                    "to verify the key exists and the policy lists the EMR role ARN.",
                    "Check AWS CloudTrail for kms:Decrypt deny events to confirm the fix.",
                ],
                rollback_steps=[
                    "Remove the principal from the KMS key policy if the access was unintended.",
                    "Remove the KMS statement from the IAM role policy if access should be revoked.",
                ],
                patch_hint=PatchHint(
                    file="infra/terraform/kms.tf",
                    changes=[
                        "# 1. Add to the IAM role policy (identity-based policy):",
                        *iam_json.splitlines(),
                        "",
                        "# 2. Add to the KMS key policy (resource-based policy):",
                        *key_policy_json.splitlines(),
                    ],
                ),
            )
        )


# ---------------------------------------------------------------------------
# Policy JSON generators
# ---------------------------------------------------------------------------

def _s3_policy_statement(finding: S3AccessFinding) -> dict:
    resources = [f"arn:aws:s3:::{finding.bucket}"]
    if "s3:GetObject" in finding.inferred_actions or "s3:PutObject" in finding.inferred_actions:
        prefix = (finding.prefix or "").rstrip("/")
        resources.append(f"arn:aws:s3:::{finding.bucket}{prefix}/*")

    return {
        "Sid": f"HarrierS3Access{_sid_suffix(finding.bucket)}",
        "Effect": "Allow",
        "Action": sorted(finding.inferred_actions) or ["s3:GetObject", "s3:ListBucket"],
        "Resource": resources,
    }


def _kms_iam_policy_statement(finding: KMSAccessFinding) -> dict:
    resource = finding.key_arn or "*"
    return {
        "Sid": f"HarrierKMSAccess{_sid_suffix(finding.key_id or 'key')}",
        "Effect": "Allow",
        "Action": sorted(finding.inferred_actions) or ["kms:Decrypt", "kms:GenerateDataKey"],
        "Resource": resource,
    }


def _kms_key_policy_statement(finding: KMSAccessFinding) -> dict:
    principal = finding.emr_role_arn or "arn:aws:iam::<account-id>:role/<EMR-instance-profile-role>"
    return {
        "Sid": f"HarrierAllowEMRAccess{_sid_suffix(finding.key_id or 'key')}",
        "Effect": "Allow",
        "Principal": {"AWS": principal},
        "Action": sorted(finding.inferred_actions) or ["kms:Decrypt", "kms:GenerateDataKey"],
        "Resource": "*",
    }


# ---------------------------------------------------------------------------
# Extraction helpers
# ---------------------------------------------------------------------------

def _extract_s3_resource(text: str) -> tuple[str | None, str | None, str | None]:
    """Return (bucket, prefix, key) extracted from error text."""
    # Try s3:// URI first
    match = _S3_URI_RE.search(text)
    if match:
        bucket = match.group(1)
        path = match.group(2) or ""
        prefix, key = _split_path(path)
        return bucket, prefix or None, key or None

    # Fall back to S3 ARN
    match = _S3_ARN_RE.search(text)
    if match:
        bucket = match.group(1)
        path = match.group(2) or ""
        prefix, key = _split_path(path)
        return bucket, prefix or None, key or None

    return None, None, None


def _extract_kms_resource(text: str) -> tuple[str | None, str | None, str | None, str | None]:
    """Return (key_arn, key_id, region, account_id)."""
    match = _KMS_ARN_RE.search(text)
    if match:
        region = match.group(1)
        account_id = match.group(2)
        key_id = match.group(3)
        key_arn = f"arn:aws:kms:{region}:{account_id}:key/{key_id}"
        return key_arn, key_id, region, account_id
    return None, None, None, _extract_account_id(text)


def _extract_emr_role_from_evidence(evidence: list[EvidenceItem]) -> str | None:
    for item in evidence:
        text = _evidence_text(item)
        role = _extract_role_arn(text)
        if role:
            return role
    return None


def _extract_role_arn(text: str) -> str | None:
    # Full IAM role ARN
    match = _IAM_ROLE_ARN_RE.search(text)
    if match:
        return match.group(0)
    # STS assumed-role ARN — reconstruct the IAM role ARN
    match = _ASSUMED_ROLE_RE.search(text)
    if match:
        role_name = match.group(1)
        account_id = _extract_account_id(text)
        if account_id:
            return f"arn:aws:iam::{account_id}:role/{role_name}"
        return f"arn:aws:iam::<account-id>:role/{role_name}"
    return None


def _extract_account_id(text: str) -> str | None:
    match = _ACCOUNT_ID_RE.search(text)
    return match.group(1) if match else None


def _infer_s3_actions(text: str) -> list[str]:
    actions: list[str] = []
    for pattern, action in _S3_ACTION_PATTERNS:
        if pattern.search(text):
            actions.append(action)

    if not actions:
        # Default to the most common Spark read permissions
        if _WRITE_SIGNALS.search(text):
            actions = ["s3:PutObject", "s3:ListBucket"]
        else:
            actions = ["s3:GetObject", "s3:ListBucket"]

    return sorted(set(actions))


def _infer_kms_actions(text: str) -> list[str]:
    actions: list[str] = []
    for pattern, action in _KMS_ACTION_PATTERNS:
        if pattern.search(text):
            actions.append(action)

    if not actions:
        # EMR jobs almost always need both Decrypt and GenerateDataKey
        actions = ["kms:Decrypt", "kms:GenerateDataKey"]

    return sorted(set(actions))


def _is_s3_access_denied(text: str) -> bool:
    return bool(_S3_ACCESS_DENIED_SIGNAL.search(text)) and bool(_S3_URI_RE.search(text) or _S3_ARN_RE.search(text))


def _is_kms_access_denied(text: str) -> bool:
    return bool(_KMS_ACCESS_DENIED_SIGNAL.search(text)) and bool(_S3_ACCESS_DENIED_SIGNAL.search(text))


def _s3_resource_arn(bucket: str, prefix: str | None) -> str:
    if prefix:
        return f"arn:aws:s3:::{bucket}{prefix}"
    return f"arn:aws:s3:::{bucket}"


def _split_path(path: str) -> tuple[str, str]:
    """Split an S3 path into (prefix_dir, key). prefix is everything up to the last '/'."""
    if not path or path == "/":
        return "", ""
    parts = path.rsplit("/", 1)
    if len(parts) == 2 and parts[1]:
        return parts[0] or "/", parts[1]
    return path, ""


def _evidence_text(item: EvidenceItem) -> str:
    return "\n".join(v for v in [item.source, item.signal, item.excerpt] if v)


def _sid_suffix(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", value.title())[:16]
