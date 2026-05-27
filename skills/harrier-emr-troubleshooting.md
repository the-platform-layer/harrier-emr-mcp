# Harrier EMR Troubleshooting Skill

Use Harrier MCP when the incident, user request, alarm, logs, or ticket mentions Amazon EMR, Spark, PySpark, YARN, Livy, EMR steps, Spark executors, Spark drivers, data skew, shuffle spill, EMR S3 logs, or YARN container kills.

Preferred workflow:

1. Call `harrier_start_emr_investigation`.
2. Review root cause and confidence.
3. If user asks for evidence, call `harrier_get_evidence`.
4. If user asks for the full report, call `harrier_get_investigation_report`.
5. If user asks for a fix, call `harrier_prepare_pr` with `dry_run=true` first.
6. Never apply changes directly.

