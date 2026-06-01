# Harrier Initial Diagnosis Report

> These are initial triage checks, not the final root-cause analysis. Harrier uses them to decide which area to investigate in detail next.

## Quick Readout

| Item | Result |
| --- | --- |
| Likely investigation path | Infrastructure |
| Most suspicious signal | `S3_ACCESS_DENIED` |
| Confidence | High |
| Report phase | Initial triage, not final RCA |

## Visual Check Map

```text
Initial Triage
├─ Infrastructure ISSUE
│  ├─ IAM role UNKNOWN
│  ├─ S3 access ISSUE
│  └─ KMS access UNKNOWN
├─ Data UNKNOWN
├─ Spark Runtime UNKNOWN
└─ Observability PASS
```

## Evidence Card

**Observed:** `AccessDenied while reading s3://demo-bucket/blocked/input.csv`

**Interpretation:** S3 permissions prevent the job from reading or writing an object path.

**Next check:** Inspect S3 bucket and prefix permissions for the EMR role.

## Log Excerpt

```log
AccessDenied while reading s3://demo-bucket/blocked/input.csv
PermissionError: Amazon S3 returned 403 Forbidden for bucket/key in demo path
```

