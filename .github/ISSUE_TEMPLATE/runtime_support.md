---
name: Runtime support request
about: Request support for a runtime, log layout, or AWS deployment shape
title: "[Runtime]: "
labels: runtime, needs-triage
assignees: ""
---

## Runtime Shape

Describe the EMR runtime and deployment shape.

## Identifiers Available

- cluster ID:
- step ID:
- application ID:
- job run ID:
- virtual cluster ID:
- EKS cluster / namespace:

## Logs Available

Where are driver, executor, controller, CloudWatch, or Kubernetes logs stored?

## Desired Diagnosis

What should Harrier be able to identify?

## Access Constraints

- [ ] Harrier can read S3 logs.
- [ ] Harrier can read CloudWatch logs.
- [ ] Harrier can read CloudWatch metrics.
- [ ] Harrier can call EMR APIs for this runtime.
- [ ] Harrier can call Kubernetes APIs for EMR on EKS.
- [ ] Kubernetes access is not available or should remain optional.
