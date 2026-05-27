# MCP Tool Contracts

Production tools:

- `harrier_start_emr_investigation`
- `harrier_get_investigation_report`
- `harrier_get_evidence`
- `harrier_prepare_pr`

Demo scenario commands are not MCP tools in this repository.

## Server

Harrier uses the Python MCP SDK `FastMCP`.

Local default transport:

```text
streamable-http
```

Local default endpoint:

```text
http://127.0.0.1:8000/mcp
```

Override with:

```text
HARRIER_MCP_TRANSPORT
HARRIER_MCP_HOST
HARRIER_MCP_PORT
HARRIER_MCP_PATH
```

## `harrier_start_emr_investigation`

Static Slice 1 behavior: validates input and returns a placeholder investigation with `UNKNOWN` root cause.

Required input:

```text
account_id
region
cluster_id
```

Optional input:

```text
application_id
step_id
time_window
repo
database_connection
create_pr
```

Output:

```text
investigation_id
status
root_cause
evidence_summary
recommendations
next_tools
```

## `harrier_get_investigation_report`

Static Slice 1 behavior: returns a placeholder report.

Required input:

```text
investigation_id
```

Optional input:

```text
format: json | markdown
```

## `harrier_get_evidence`

Static Slice 1 behavior: returns an empty evidence list.

Required input:

```text
investigation_id
```

Optional input:

```text
evidence_type
severity
```

Supported evidence types:

```text
driver_logs
executor_logs
controller_logs
metrics
spark
iam
code
db
all
```

DB-related findings include:

```text
DB_CONNECTION_FAILURE
DB_LOCK_TIMEOUT
DB_PARTITION_HOTSPOT
DB_LARGE_JOIN_SPILL
DB_BAD_SQL_PLAN
DB_QUERY_PERFORMANCE
DB_MISSING_INDEX
```

Harrier may suggest PR-ready SQL or Spark JDBC changes for DB findings, but it must never apply DB changes directly.

## `harrier_prepare_pr`

Static Slice 1 behavior: returns a PR preview for `dry_run=true` and blocks real PR creation.

Required input:

```text
investigation_id
repo
```

Optional input:

```text
recommendation_ids
dry_run
```

`dry_run=false` remains blocked until an approved repository allowlist is implemented.
