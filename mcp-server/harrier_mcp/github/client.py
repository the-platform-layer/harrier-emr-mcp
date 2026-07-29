"""GitHub client abstraction for Harrier PR creation."""

from __future__ import annotations

import base64
import json
from typing import Any, Protocol
from urllib import error, request

from harrier_mcp.models.tool_contracts import PreparePrRepoContext


class GitHubClient(Protocol):
    def get_branch_sha(self, repo: PreparePrRepoContext, branch: str) -> str:
        """Return the commit SHA for a branch."""

    def create_branch(self, repo: PreparePrRepoContext, branch: str, sha: str) -> None:
        """Create a branch ref at the supplied SHA."""

    def get_file_sha(self, repo: PreparePrRepoContext, path: str, branch: str) -> str | None:
        """Return an existing file SHA on a branch, or None when absent."""

    def get_file_content(
        self,
        owner: str,
        repo: str,
        path: str,
        ref: str = "main",
    ) -> str | None:
        """Return the decoded UTF-8 content of a file, or None when absent."""

    def put_file(
        self,
        repo: PreparePrRepoContext,
        path: str,
        content: str,
        message: str,
        branch: str,
        sha: str | None = None,
    ) -> None:
        """Create or update a UTF-8 file on a branch."""

    def create_pull_request(
        self,
        repo: PreparePrRepoContext,
        title: str,
        body: str,
        head: str,
        base: str,
    ) -> str:
        """Create a pull request and return its browser URL."""


class RestGitHubClient:
    """Small GitHub REST API client using the standard library."""

    def __init__(self, token: str, *, api_url: str = "https://api.github.com", timeout: int = 15):
        self._token = token
        self._api_url = api_url.rstrip("/")
        self._timeout = timeout

    def get_branch_sha(self, repo: PreparePrRepoContext, branch: str) -> str:
        payload = self._request("GET", f"/repos/{repo.owner}/{repo.name}/git/ref/heads/{branch}")
        return str(payload["object"]["sha"])

    def create_branch(self, repo: PreparePrRepoContext, branch: str, sha: str) -> None:
        self._request(
            "POST",
            f"/repos/{repo.owner}/{repo.name}/git/refs",
            {
                "ref": f"refs/heads/{branch}",
                "sha": sha,
            },
        )

    def get_file_sha(self, repo: PreparePrRepoContext, path: str, branch: str) -> str | None:
        try:
            payload = self._request(
                "GET",
                f"/repos/{repo.owner}/{repo.name}/contents/{path}?ref={branch}",
            )
        except error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise
        return str(payload.get("sha") or "")

    def put_file(
        self,
        repo: PreparePrRepoContext,
        path: str,
        content: str,
        message: str,
        branch: str,
        sha: str | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha:
            payload["sha"] = sha
        self._request("PUT", f"/repos/{repo.owner}/{repo.name}/contents/{path}", payload)

    def create_pull_request(
        self,
        repo: PreparePrRepoContext,
        title: str,
        body: str,
        head: str,
        base: str,
    ) -> str:
        payload = self._request(
            "POST",
            f"/repos/{repo.owner}/{repo.name}/pulls",
            {
                "title": title,
                "body": body,
                "head": head,
                "base": base,
                "maintainer_can_modify": True,
            },
        )
        return str(payload.get("html_url") or payload.get("url") or "")

    def get_file_content(self, owner: str, repo: str, path: str, ref: str = "main") -> str | None:
        """Return the decoded UTF-8 content of a file, or None if it does not exist.

        Never modifies the repository — this is a read-only operation.
        """
        clean_path = path.lstrip("/")
        try:
            payload = self._request(
                "GET",
                f"/repos/{owner}/{repo}/contents/{clean_path}?ref={ref}",
            )
        except error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise
        raw = payload.get("content", "")
        encoding = payload.get("encoding", "base64")
        if encoding == "base64":
            return base64.b64decode(raw.replace("\n", "")).decode("utf-8", errors="replace")
        return raw

    def file_url(self, owner: str, repo: str, path: str, ref: str, line: int | None = None) -> str:
        """Return a human-readable GitHub blob URL for use in evidence source_uri."""
        base = f"https://github.com/{owner}/{repo}/blob/{ref}/{path.lstrip('/')}"
        return f"{base}#L{line}" if line else base

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = None
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "User-Agent": "harrier-emr-mcp",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = request.Request(
            f"{self._api_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        with request.urlopen(req, timeout=self._timeout) as response:
            body = response.read().decode("utf-8")
        if not body:
            return {}
        return json.loads(body)
