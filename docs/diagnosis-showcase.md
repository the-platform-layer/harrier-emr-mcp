# Diagnosis Report Showcase

Harrier reports are designed to be read by humans first. They are initial triage
reports, not final root-cause analysis.

## Report Shape

1. Quick Readout
2. Initial Triage Board
3. Visual Check Map
4. Evidence Cards
5. Log Excerpts
6. Inconclusive Checks
7. What Harrier Will Explore Next
8. Plain-English Readout

## Examples

- [Infrastructure: S3 access denied](https://github.com/the-platform-layer/harrier-emr-mcp/blob/main/examples/showcase/infra-s3-access-denied.md)
- [Data: bad input data](https://github.com/the-platform-layer/harrier-emr-mcp/blob/main/examples/showcase/data-bad-input.md)

## Design Principles

- Put the likely investigation area at the top.
- Use pass/fail/inconclusive language consistently.
- Keep log excerpts visually distinct from explanation text.
- Show why a signal matters before recommending action.
- Preserve uncertainty when evidence is incomplete.
