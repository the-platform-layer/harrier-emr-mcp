# Diagnosis Report Showcase

Harrier reports are designed to be read by humans first. They are initial triage
reports, not final root-cause analysis. The goal is to make the first pass easy
to follow: what failed, what was checked, what evidence supports it, what remains
open, and what a safe remediation path would look like.

The screenshots below were captured from a production Harrier investigation of
an EMR on EC2 executor out-of-memory scenario.

## Report Shape

1. Quick Readout
2. Initial Triage Board
3. Visual Check Map
4. Evidence Cards
5. Log Excerpts
6. Inconclusive Checks
7. What Harrier Will Explore Next

## Root Cause And Findings

The report starts with the likely root cause and a compact findings table. This
keeps the operator oriented before they scroll into detailed evidence.

![Harrier production diagnosis report showing executor OOM root cause and findings](assets/artifacts/production/harrier-production-root-cause-findings.png)

## Visual Check Tree

The check tree separates passed checks, issues, and checks that were not yet
performed. `NOT_CHECKED` means Harrier did not evaluate that path in the initial
triage pass; it is different from an inconclusive result after a completed check.

![Harrier production visual check tree showing infrastructure, data, Spark runtime, observability, and configuration checks](assets/artifacts/production/harrier-production-visual-check-tree.png)

## Check Status Details

The status details tables show each evaluated check as its own row. The first
column is the human name, while the check ID stays available for automation and
follow-up prompts.

![Harrier production check status details with passed and issue tables](assets/artifacts/production/harrier-production-check-status-details.png)

## Evidence Cards

Evidence cards summarize the collected signals without forcing the operator to
read raw log streams first.

![Harrier production evidence cards table with OOM and executor loss signals](assets/artifacts/production/harrier-production-evidence-cards.png)

## Log Excerpts

Log excerpts are visually separated from explanatory text. They preserve the
important failure signal while keeping the report readable.

![Harrier production log excerpt showing executor OutOfMemoryError stack trace](assets/artifacts/production/harrier-production-log-excerpts.png)

## Follow-Up Checks

Checks requiring follow-up are grouped separately from passed checks and known
issues. This makes it clear what Harrier has not validated yet.

![Harrier production not checked follow-up table](assets/artifacts/production/harrier-production-not-checked-follow-up.png)

## Dry-Run PR Preview

When Harrier prepares remediation, it stays dry-run first. The preview shows the
files that would change, patch hints, recommendation IDs, and risk levels.

![Harrier production dry-run PR preview showing files to change and patch hints](assets/artifacts/production/harrier-production-pr-preview-files-patches.png)

## Validation And Rollback

Each recommendation includes validation steps and a rollback plan so the operator
can reason about the change before asking Harrier to create a pull request.

![Harrier production recommendation details with validation steps and rollback plan](assets/artifacts/production/harrier-production-recommendation-validation-rollback.png)

## Safety Notice

The preview ends by stating what Harrier did not do. This keeps advisory output
separate from actual production mutation.

![Harrier production safety notice and next steps for dry-run pull request preview](assets/artifacts/production/harrier-production-safety-notice-next-steps.png)

## Examples

- [Infrastructure: S3 access denied](https://github.com/the-platform-layer/harrier-emr-mcp/blob/main/examples/showcase/infra-s3-access-denied.md)
- [Data: bad input data](https://github.com/the-platform-layer/harrier-emr-mcp/blob/main/examples/showcase/data-bad-input.md)

## Design Principles

- Put the likely investigation area at the top.
- Use pass, issue, not checked, and inconclusive language consistently.
- Keep log excerpts visually distinct from explanation text.
- Show why a signal matters before recommending action.
- Preserve uncertainty when evidence is incomplete.
