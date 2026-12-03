"""App wiring: static UI serving, CLI, and the committed OpenAPI contract."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fluxlab_api import cli
from fluxlab_api.main import create_app

REPO = Path(__file__).resolve().parents[2]
COMMITTED_OPENAPI = REPO / "web" / "src" / "api" / "openapi.json"


def test_serves_a_built_ui_next_to_the_api(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>FluxLab</title>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('hi')")
    client = TestClient(create_app(web_dist=tmp_path))
    assert "FluxLab" in client.get("/").text
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/api/health").json()["status"] == "ok"


def test_without_a_built_ui_the_root_says_how_to_get_one(client):
    body = client.get("/").json()
    assert "pnpm" in body["detail"] and body["api_docs"] == "/api/docs"
    assert client.get("/api/docs").status_code == 200


def test_openapi_publishes_the_frame_headers(client):
    doc = client.get("/api/openapi.json").json()
    schemas = doc["components"]["schemas"]
    assert {"Scene", "Coil", "Target", "SliceHeader", "ArrowsHeader", "ForceArrowsHeader", "ForceStats",
            "TargetProperties", "FieldStats", "ArraySpec", "ProbeResponse", "HoldMapHeader", "Scorecard",
            "ScoreStatistic", "CoilClearance", "WorkspaceRegions"} <= set(schemas)
    for path in ("/api/compute/slice", "/api/compute/arrows", "/api/compute/force-arrows", "/api/compute/hold-map"):
        ok = doc["paths"][path]["post"]["responses"]["200"]
        assert list(ok["content"]) == ["application/vnd.fluxlab.frame"]


def test_committed_openapi_matches_the_app(client):
    """web/src/api/openapi.json is what the TypeScript types are generated from.
    If this fails, run tools/gen-types.sh and commit the result."""
    assert json.loads(COMMITTED_OPENAPI.read_text()) == client.get("/api/openapi.json").json()


def test_cli_rejects_a_web_dist_without_index(tmp_path, capsys):
    with pytest.raises(SystemExit):
        cli.main(["serve", "--web-dist", str(tmp_path)])
    assert "index.html" in capsys.readouterr().err


def test_cli_serve_starts_uvicorn_on_localhost_by_default(monkeypatch, capsys):
    calls = {}
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **kw: calls.update(kw, app=app))
    cli.main(["serve", "--port", "8123"])
    assert calls["host"] == "127.0.0.1" and calls["port"] == 8123
    assert "http://127.0.0.1:8123" in capsys.readouterr().out
