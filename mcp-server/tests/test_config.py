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


def test_from_env_reads_s3_store_settings(monkeypatch):
    monkeypatch.setenv("HARRIER_STORAGE_BACKEND", "s3")
    monkeypatch.setenv("HARRIER_S3_STORE_BUCKET", "harrier-investigations")
    monkeypatch.setenv("HARRIER_S3_STORE_PREFIX", "/demo/reports/")

    config = HarrierConfig.from_env()

    assert config.storage_backend == "s3"
    assert config.s3_store_bucket == "harrier-investigations"
    assert config.s3_store_prefix == "demo/reports"
