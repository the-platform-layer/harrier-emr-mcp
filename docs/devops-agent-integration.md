# AWS DevOps Agent Integration

Register Harrier as a custom MCP server in AWS DevOps Agent.

Requirements:

- Streamable HTTP transport
- One supported authentication model: OAuth 2.0, API key/token, or AWS SigV4
- Tool allowlisting for read-only investigation tools
- Separate allowlisting for write-capable PR creation

Harrier has no standalone UI. Operators interact with AWS DevOps Agent.

