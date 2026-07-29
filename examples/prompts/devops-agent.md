# DevOps Agent Prompt Library

## EMR On EC2 Failed Step

```text
Use Harrier to investigate EMR cluster j-XXXXXXXXXXXXX and step s-XXXXXXXXXXXXX
in ap-southeast-2. Show the initial diagnosis report, visual check map, evidence
cards, log excerpts, inconclusive checks, and next investigation steps. Treat the
report as initial triage, not final RCA.
```

## EMR Serverless Failed Job Run

```text
Use Harrier to investigate EMR Serverless application 00f0000000000000 and job
run 00g0000000000000 in ap-southeast-2. Explain the likely area, pass/fail
checks, evidence cards, and what should be investigated next.
```

## EMR On EKS Failed Job Run

```text
Use Harrier to investigate EMR on EKS virtual cluster vc-00000000000000000 and
job run 0000000000000000000. If Kubernetes pod evidence is available, include pod
phase, container status, restart count, image pull state, eviction, and pending
reason in the diagnosis.
```

## Existing Investigation Report

```text
Use Harrier to get investigation report inv-local-285a92e09df0. Summarize the
high-level issue category, visual check map, evidence cards, log excerpts,
inconclusive checks, and next steps. Avoid raw JSON.
```

## PR Preview

```text
Use Harrier to prepare a dry-run PR preview for investigation inv-local-285a92e09df0.
Target repo acme/spark-jobs with base branch main. Only include PR-ready
recommendations. Show the files Harrier would change, any machine-applicable
source edits, validation steps, rollback steps, and risk level. Do not create a PR.
```

## Side-By-Side Runtime Comparison

```text
Use Harrier to compare one EC2, one Serverless, and one EKS investigation report.
Show how the visual check map, evidence sources, and recommendations differ by
runtime. Keep the explanation human-readable.
```
