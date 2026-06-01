# Claude Project Notes

Start with `AGENTS.md`. It is the canonical repository guide for architecture, safe defaults, commands, and review expectations.

When changing this repo, keep the output format human-first: the initial diagnosis report should clearly separate quick readout, visual checks, evidence cards, log excerpts, inconclusive checks, and next exploration steps.

Use these commands before handing work back:

```bash
make test
make lint
```

If infrastructure or workflow files changed, also validate Terraform and workflow YAML.
