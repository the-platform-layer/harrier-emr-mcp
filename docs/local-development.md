# Local Development

```bash
cd mcp-server
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python3 -m pytest
```

Run the local MCP server:

```bash
../scripts/local-run.sh
```

Local investigation reports are written to the OS temp directory by default:

```text
<tmp>/harrier-emr-mcp/investigations
```

Override that location with:

```bash
export HARRIER_LOCAL_STORE_DIR=/path/to/harrier-investigations
```

Enable real GitHub PR creation only for a local allowlisted target:

```bash
export HARRIER_ALLOW_PR_CREATION=true
export HARRIER_PR_REPO_ALLOWLIST=owner/name
export HARRIER_GITHUB_TOKEN=ghp_...
```

Then call `harrier_prepare_pr` with `dry_run=false` and `allow_pr_creation=true`. Dry-run preview remains the default.
