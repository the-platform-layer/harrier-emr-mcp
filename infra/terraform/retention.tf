resource "aws_s3_bucket_lifecycle_configuration" "harrier_investigation_store" {
  bucket = aws_s3_bucket.harrier_investigation_store.id

  rule {
    id     = "expire-investigation-reports"
    status = "Enabled"

    filter {
      prefix = "${var.investigation_store_prefix}/"
    }

    expiration {
      days = var.investigation_report_retention_days
    }
  }
}
