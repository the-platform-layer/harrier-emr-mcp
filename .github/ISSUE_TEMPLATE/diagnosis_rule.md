---
name: Diagnosis rule request
about: Ask Harrier to recognize a new failure pattern
title: "[Diagnosis rule]: "
labels: diagnosis, needs-triage
assignees: ""
---

## Failure Pattern

What failure should Harrier recognize?

## Runtime Scope

- [ ] EMR on EC2
- [ ] EMR Serverless
- [ ] EMR on EKS
- [ ] Applies across runtimes

## Safe Log Excerpt

```log
Paste a redacted excerpt.
```

## Expected Category

Examples: `S3_ACCESS_DENIED`, `BAD_INPUT_DATA`, `EXECUTOR_OOM`.

## Recommended Next Step

What should Harrier tell the operator to check or fix?

## Evidence Source

- [ ] S3 step or container logs
- [ ] CloudWatch logs
- [ ] CloudWatch metrics
- [ ] EMR API metadata
- [ ] Kubernetes pod diagnostics
- [ ] Other:

## Checklist

- [ ] The excerpt is redacted.
- [ ] The expected finding category is named.
- [ ] The runtime and evidence source are clear.
