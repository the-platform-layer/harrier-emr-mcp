# Harrier Knowledgebase

This directory stores durable Harrier issue knowledge.

- `issues/` contains known EMR/Spark issue records.
- `issues/index.json` is the machine-readable lookup index.
- `templates/known-issue.md` is the human-readable issue template.

Use `scripts/archive_known_issue.py` to create and validate records.

The knowledgebase must stay redacted. Do not store raw secrets, credentials, private customer data, or complete unreviewed logs.
