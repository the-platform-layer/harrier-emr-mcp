# Harrier Initial Diagnosis Report

> These are initial triage checks, not the final root-cause analysis. Harrier uses them to decide which area to investigate in detail next.

## Quick Readout

| Item | Result |
| --- | --- |
| Likely investigation path | Data |
| Most suspicious signal | `BAD_INPUT_DATA` |
| Confidence | High |
| Report phase | Initial triage, not final RCA |

## Visual Check Map

```text
Initial Triage
├─ Infrastructure UNKNOWN
├─ Data ISSUE
│  ├─ Input path UNKNOWN
│  ├─ Input records/schema ISSUE
│  └─ SQL/database path UNKNOWN
├─ Spark Runtime UNKNOWN
└─ Observability PASS
```

## Evidence Card

**Observed:** `CSV malformed; schema mismatch with corrupt record`

**Interpretation:** The Spark job encountered malformed or schema-incompatible input data.

**Next check:** Inspect bad-record, schema, CSV, JSON, or Parquet parse evidence.

## Log Excerpt

```log
CSV malformed; schema mismatch with corrupt record
|event_id|customer_id|amount      |event_ts       |
|evt-002 |cust-002   |not-a-number|2026-01-01... |
```

