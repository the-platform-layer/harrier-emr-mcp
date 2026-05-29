"""S3-backed investigation report storage."""

from __future__ import annotations

from typing import Any

import boto3
from botocore.exceptions import ClientError

from harrier_mcp.models.report import InvestigationReport


class S3InvestigationStore:
    def __init__(
        self,
        *,
        bucket: str,
        prefix: str = "investigations",
        s3_client: Any | None = None,
    ) -> None:
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self.s3_client = s3_client or boto3.client("s3")

    def save_report(self, report: InvestigationReport) -> None:
        self.s3_client.put_object(
            Bucket=self.bucket,
            Key=self._key_for(report.investigation_id),
            Body=report.model_dump_json(indent=2).encode("utf-8"),
            ContentType="application/json",
            ServerSideEncryption="AES256",
        )

    def get_report(self, investigation_id: str) -> InvestigationReport | None:
        try:
            response = self.s3_client.get_object(
                Bucket=self.bucket,
                Key=self._key_for(investigation_id),
            )
        except ClientError as error:
            if _is_not_found(error):
                return None
            raise

        body = response["Body"].read()
        if isinstance(body, bytes):
            payload = body.decode("utf-8")
        else:
            payload = str(body)
        return InvestigationReport.model_validate_json(payload)

    def _key_for(self, investigation_id: str) -> str:
        safe_id = _safe_investigation_id(investigation_id)
        key = f"{safe_id}.json"
        return f"{self.prefix}/{key}" if self.prefix else key


def _safe_investigation_id(investigation_id: str) -> str:
    safe_id = "".join(char for char in investigation_id if char.isalnum() or char in "-_")
    if not safe_id:
        raise ValueError("investigation_id must contain at least one safe character")
    return safe_id


def _is_not_found(error: ClientError) -> bool:
    code = error.response.get("Error", {}).get("Code")
    status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return code in {"NoSuchKey", "NoSuchBucket", "404", "NotFound"} or status == 404
