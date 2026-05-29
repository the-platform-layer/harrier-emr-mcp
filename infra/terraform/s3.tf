resource "aws_s3_bucket" "harrier_investigation_store" {
  bucket        = "${local.project}-investigations-${data.aws_caller_identity.current.account_id}-${var.aws_region}"
  force_destroy = true

  tags = local.tags
}

resource "aws_s3_bucket_public_access_block" "harrier_investigation_store" {
  bucket = aws_s3_bucket.harrier_investigation_store.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "harrier_investigation_store" {
  bucket = aws_s3_bucket.harrier_investigation_store.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}
