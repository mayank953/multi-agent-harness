"""AWS adapters, all offline: stubs stand in for Bedrock, S3, Secrets Manager
and Redis, so these run in CI with no credentials and no network."""
import pytest

from harness_demo import models
from harness_demo.models import PROVIDERS, get_model


# ---------------------------------------------------------------- Bedrock
def test_bedrock_needs_no_api_key():
    assert "bedrock_converse" in PROVIDERS and PROVIDERS["bedrock_converse"] is None


def test_bedrock_model_is_built_by_init_chat_model(monkeypatch):
    seen = {}
    monkeypatch.setattr(models, "_installed", lambda module: True)
    monkeypatch.setattr(models, "init_chat_model",
                        lambda name, **kw: seen.update(name=name, **kw) or "built")
    assert get_model("bedrock_converse:us.example.model-v1:0") == "built"
    assert seen == {"name": "bedrock_converse:us.example.model-v1:0",
                    "temperature": 0, "max_retries": 2}


def test_bedrock_without_the_extra_says_how_to_install(monkeypatch):
    monkeypatch.setattr(models, "_installed", lambda module: False)
    with pytest.raises(ImportError, match="uv sync --extra aws"):
        get_model("bedrock_converse:us.example.model-v1:0")
