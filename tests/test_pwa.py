import json
from pathlib import Path

import pytest

import app as app_module

STATIC = Path("static")


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def test_manifest_is_valid_json_with_required_fields():
    data = json.loads((STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert data["display"] == "standalone"
    assert data["start_url"] == "/dashboard"
    assert any(i["sizes"] == "512x512" for i in data["icons"])


def test_icons_exist():
    assert (STATIC / "icons" / "icon-192.png").exists()
    assert (STATIC / "icons" / "icon-512.png").exists()


def test_service_worker_is_served_from_root(client):
    resp = client.get("/sw.js")
    assert resp.status_code == 200
    assert resp.headers["Service-Worker-Allowed"] == "/"
    assert "no-cache" in resp.headers["Cache-Control"]


def test_pages_link_the_manifest(client):
    resp = client.get("/login")
    assert b'rel="manifest"' in resp.data