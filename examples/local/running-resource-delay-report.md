# Harrier Initial Diagnosis Report

> These are initial triage checks, not the final root-cause analysis. Harrier uses them to decide which area to investigate in detail next.

## Quick Readout

| Item | Result |
| --- | --- |
| Likely investigation path | Infrastructure |
| Most suspicious signal | `RUNNING_JOB_RESOURCE_DELAY` |
| Confidence | Medium-High |
| Report phase | Initial triage, not final RCA |

## Visual Check Map

```text
Initial Triage
├─ Infrastructure WARN
│  ├─ IAM role UNKNOWN
│  ├─ S3 access UNKNOWN
│  ├─ KMS access UNKNOWN
│  ├─ Cluster capacity WARN
│  └─ Bootstrap actions UNKNOWN
├─ Data UNKNOWN
├─ Spark Runtime UNKNOWN
├─ Observability UNKNOWN
│  ├─ Driver/executor logs UNKNOWN
│  └─ CloudWatch metrics PASS
└─ Configuration UNKNOWN
```

## Evidence Card

**Observed:** `6 YARN container(s) pending.`

**Interpretation:** The Spark job is still running and appears delayed by cluster resource pressure or executor allocation constraints.

**Next check:** Review YARN pending containers and cluster resource availability.

