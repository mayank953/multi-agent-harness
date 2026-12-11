"""AWS adapters, all offline: stubs stand in for Bedrock, S3, Secrets Manager
and Redis, so these run in CI with no credentials and no network."""
import io
from types import SimpleNamespace

import pytest

from harness_demo import docs_source, models
from harness_demo.config import ROOT, Settings
from harness_demo.docs_source import load_docs, parse_s3_uri
from harness_demo.models import PROVIDERS, get_model
from harness_demo.tools import search_docs
from harness_demo.user_context import DEMO_USERS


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


# ---------------------------------------------------------------- docs from S3
class StubS3:
    """Just the two S3 calls docs_source makes, serving the real handbook,
    one object per page so pagination is exercised."""

    def __init__(self, files):
        self.files, self.lists, self.gets = files, 0, 0
        self.down = False

    def get_paginator(self, op):
        assert op == "list_objects_v2"
        return self

    def paginate(self, Bucket, Prefix):
        assert (Bucket, Prefix) == ("handbook", "docs/")
        if self.down:
            raise ConnectionError("S3 unreachable")
        self.lists += 1
        keys = [Prefix + n for n in self.files] + [Prefix + "README.txt"]
        return [{"Contents": [{"Key": k}]} for k in keys]

    def get_object(self, Bucket, Key):
        self.gets += 1
        return {"Body": io.BytesIO(self.files[Key.rsplit("/", 1)[-1]].encode())}


@pytest.fixture
def s3(monkeypatch):
    docs_source.clear_cache()
    files = {p.name: p.read_text() for p in (ROOT / "data" / "docs").glob("*.md")}
    stub = StubS3(files)
    monkeypatch.setattr(docs_source, "_s3_client", lambda: stub)
    yield stub
    docs_source.clear_cache()


def test_s3_uri_is_parsed_as_bucket_and_folder():
    assert parse_s3_uri("s3://handbook/docs") == ("handbook", "docs/")
    assert parse_s3_uri("s3://handbook") == ("handbook", "")
    with pytest.raises(ValueError):
        parse_s3_uri("https://handbook/docs")


def test_s3_source_returns_the_same_docs_as_the_folder(s3):
    from_s3 = load_docs(Settings(docs_s3_uri="s3://handbook/docs"))
    assert from_s3 == load_docs(Settings())          # .md only, same order


def test_s3_docs_are_cached_for_a_short_time(s3):
    now, cfg = [0.0], Settings(docs_s3_uri="s3://handbook/docs", docs_cache_seconds=60)
    load_docs(cfg, clock=lambda: now[0])
    now[0] = 59
    load_docs(cfg, clock=lambda: now[0])
    assert s3.lists == 1
    now[0] = 61
    load_docs(cfg, clock=lambda: now[0])
    assert s3.lists == 2


def test_stale_docs_are_served_if_s3_fails_after_the_first_load(s3):
    now, cfg = [0.0], Settings(docs_s3_uri="s3://handbook/docs")
    first = load_docs(cfg, clock=lambda: now[0])
    s3.down, now[0] = True, 120
    assert load_docs(cfg, clock=lambda: now[0]) == first
    docs_source.clear_cache()
    with pytest.raises(ConnectionError):
        load_docs(cfg, clock=lambda: now[0])


@pytest.mark.parametrize("user", ["mayank", "alex"])
def test_search_and_role_filter_are_identical_with_s3(s3, monkeypatch, user):
    run = SimpleNamespace(context=DEMO_USERS[user])
    questions = ["salary bands", "annual leave days", "expense limit"]
    local = [search_docs.func(q, run) for q in questions]
    monkeypatch.setenv("DOCS_S3_URI", "s3://handbook/docs")
    assert [search_docs.func(q, run) for q in questions] == local
    assert ("band" in local[0].lower()) == (user == "alex")    # HR-only doc
