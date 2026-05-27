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
