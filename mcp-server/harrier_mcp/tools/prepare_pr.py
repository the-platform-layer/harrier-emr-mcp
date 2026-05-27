def prepare_pr(payload: dict) -> dict:
    dry_run = payload.get("dry_run", True)
    if not dry_run:
        return {
            "status": "blocked",
            "reason": "PR creation is disabled until an approved repository allowlist is configured.",
        }

    investigation_id = payload["investigation_id"]
    return {
        "status": "prepared",
        "branch": f"harrier/{investigation_id}",
        "files_to_change": [],
        "diff_summary": [],
        "pr_title": f"chore: add Harrier investigation report for {investigation_id}",
        "pr_body": "Static placeholder PR preview.",
    }

