# {kb_id}: {title}

| Field | Value |
| --- | --- |
| KB ID | `{kb_id}` |
| Status | `{status}` |
| Finding category | `{category}` |
| Severity | `{severity}` |
| Confidence | `{confidence}` |
| First archived | `{created_at}` |
| Last updated | `{updated_at}` |
| Owner | `{owner}` |
| Related scenarios | {scenarios} |
| Source reports | {source_reports} |
| Tags | {tags} |

## Symptom

{symptom}

## Stable Signals

{signals}

## Root Cause

{root_cause}

## Fix

{fix}

## Validation

{validation}

## Rollback

{rollback}

## Promotion Checklist

- [ ] Stable log, metric, DB, IAM, or deploy-mode signal identified.
- [ ] `FindingCategory` added or intentionally reused.
- [ ] `PatternRule` / `ClassificationRule` added.
- [ ] Recommendation factory added or updated.
- [ ] MCP unit tests added.
- [ ] Demo scenario and expected findings added.
- [ ] Full validation suite passed.

## Safety Notes

- Keep this record redacted.
- Store short signatures, not full raw logs.
- PR-ready recommendations must stay deterministic and evidence-backed.
