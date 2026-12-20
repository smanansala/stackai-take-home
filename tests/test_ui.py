import json
import logging
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import PAGE, create_app
from tests.test_pipeline import Q, api_for, brain
from tests.test_retrieval import DOCS, settings_for

HTML = PAGE.read_text()


def script() -> str:
    return re.search(r"<script>(.*)</script>", HTML, re.S).group(1)


def test_the_app_serves_the_page_at_the_root(tmp_path):
    r = TestClient(create_app(settings_for(tmp_path), None)).get("/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html") and "<title>Document Q&amp;A" in r.text


def test_every_element_the_script_looks_up_exists_in_the_page():
    ids = set(re.findall(r'\$\("([\w-]+)"\)', script()))
    assert ids and all(f'id="{i}"' in HTML for i in ids), ids - set(re.findall(r'id="([\w-]+)"', HTML))


def test_the_page_never_puts_untrusted_text_into_html():
    assert "innerHTML" not in HTML and "insertAdjacentHTML" not in HTML and "document.write" not in HTML


def test_the_page_only_calls_endpoints_that_exist(tmp_path):
    paths = TestClient(create_app(settings_for(tmp_path), None)).get("/openapi.json").json()["paths"]
    called = set(re.findall(r'api\("(/[\w]+)"', script()))
    assert called == {"/documents", "/ingest", "/query"} and called <= set(paths) | {"/documents"}


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_script_parses(tmp_path):
    f = tmp_path / "page.js"
    f.write_text(script())
    done = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_documents_lists_ingested_files_with_counts(tmp_path):
    api = api_for(tmp_path, brain())
    d = api.get("/documents").json()
    assert [f["file"] for f in d["files"]] == ["auto.pdf", "home.pdf"]
    assert all(f["pages"] == 2 and f["chunks"] > 0 and f["ingested_at"] for f in d["files"])
    assert d["chunks"] == sum(f["chunks"] for f in d["files"]) == d["embedded_chunks"]
    assert TestClient(create_app(settings_for(tmp_path / "empty"), None)).get("/documents").json()["files"] == []


def test_each_query_and_ingest_writes_one_log_line(tmp_path, caplog):
    with caplog.at_level(logging.INFO, logger="rag"):
        api = api_for(tmp_path, brain())
        api.post("/query", json=Q)
    lines = [json.loads(r.getMessage()) for r in caplog.records if r.name == "rag"]
    assert [l["event"] for l in lines] == ["ingest", "query"]
    q = lines[1]
    assert q["question"] == Q["question"] and q["refused"] is False and q["citations"] >= 1 and q["ms"] >= 0
    assert q["input_tokens"] > 0 and lines[0]["files"] == 2 and lines[0]["embedded"] == lines[0]["chunks"]


def test_the_page_is_revalidated_so_an_update_is_not_hidden_by_the_cache(tmp_path):
    r = TestClient(create_app(settings_for(tmp_path), None)).get("/")
    assert r.headers["cache-control"] == "no-cache"


def test_the_page_falls_back_to_search_when_no_answer_can_be_generated():
    js = script()
    assert "e.status === 502 || e.status === 503" in js and "retrieval_only: true" in js
