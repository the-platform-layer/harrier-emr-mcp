# Security Model

Harrier reads EMR metadata, S3 archived logs, CloudWatch metrics, selected repository files, selected read-only database diagnostics, and IAM role metadata.

Harrier must not directly change IAM policies, DB schemas, EMR clusters, data, or production configuration.

Write-capable tools must be separately allowlisted. PR preview is the default behavior.

For DB scenarios, Harrier may run read-only diagnostics and suggest PR-ready SQL migrations or Spark JDBC code/config changes. It must not execute schema changes, write data, kill sessions, or apply migrations directly.
