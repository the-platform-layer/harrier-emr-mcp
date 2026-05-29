from harrier_mcp.config import HarrierConfig


def test_from_env_strips_github_token_whitespace(monkeypatch):
    monkeypatch.setenv("HARRIER_GITHUB_TOKEN", "  gho_testtoken\n")

    config = HarrierConfig.from_env()

    assert config.github_token == "gho_testtoken"


def test_from_env_treats_empty_github_token_as_missing(monkeypatch):
    monkeypatch.setenv("HARRIER_GITHUB_TOKEN", " \n")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    config = HarrierConfig.from_env()

    assert config.github_token is None
