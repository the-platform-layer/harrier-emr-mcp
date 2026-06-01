# Harrier Examples

This directory contains copyable MCP requests, sample outputs, prompt examples,
and diagnosis report showcases.

| Path | Purpose |
| --- | --- |
| `local/` | No-AWS deterministic sample requests for local development |
| `ec2/` | EMR on EC2 request and output examples |
| `serverless/` | EMR Serverless request and output examples |
| `eks/` | EMR on EKS request and output examples |
| `prompts/` | AWS DevOps Agent prompt library |
| `showcase/` | Human-readable diagnosis report examples |

Run the local sample:

```bash
make local-sample
```

The static sample output is available at:

- [local/running-resource-delay-response.json](local/running-resource-delay-response.json)
- [local/running-resource-delay-report.md](local/running-resource-delay-report.md)
