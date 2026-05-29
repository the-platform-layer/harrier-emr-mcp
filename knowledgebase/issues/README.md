# Known Issues

Each known issue record captures a recurring Harrier finding, its stable signals, the safest fix path, rollback guidance, and validation history.

Issue IDs use the form `KB-0001`, `KB-0002`, and so on. The JSON index is the source of truth for lookup metadata; the markdown files are the source of truth for human guidance.

Create a new draft:

```bash
scripts/archive_known_issue.py create --title "Short issue title"
```

Validate the archive:

```bash
scripts/archive_known_issue.py check
```
