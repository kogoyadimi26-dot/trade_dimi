import base64
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from trader import dashboard, status_store


def serve(password="s3cret", data=None):
    handler = dashboard.make_handler(password, data_fn=lambda: data or {"mode": "PAPER"})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def get(server, path, password=None):
    req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{path}")
    if password is not None:
        req.add_header("Authorization", "Basic " + base64.b64encode(f"u:{password}".encode()).decode())
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_requires_password():
    s = serve()
    try:
        assert get(s, "/")[0] == 401
        assert get(s, "/api/status")[0] == 401
        assert get(s, "/api/status", password="wrong")[0] == 401
    finally:
        s.shutdown()


def test_serves_page_and_data_with_password():
    s = serve(data={"mode": "PAPER", "positions": []})
    try:
        code, body = get(s, "/", password="s3cret")
        assert code == 200 and b"Systematic Trader" in body
        code, body = get(s, "/api/status", password="s3cret")
        assert code == 200 and json.loads(body)["mode"] == "PAPER"
        assert get(s, "/nope", password="s3cret")[0] == 404
    finally:
        s.shutdown()


def test_disabled_without_password(monkeypatch):
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    started = []
    monkeypatch.setattr(dashboard.threading, "Thread", lambda *a, **k: started.append(1))
    dashboard.start_dashboard_if_configured()
    assert started == []


def test_status_store_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(status_store, "DATA_DIR", tmp_path)
    monkeypatch.setattr(status_store, "STATUS_FILE", tmp_path / "status.json")

    class S:
        symbol, action, score, reason = "NVDA", "SELL", -0.5, "why"

    status_store.record_cycle("ok", results=[("NVDA", "SELL")], signals=[S()])
    got = status_store.load_status()
    assert got["status"] == "ok"
    assert got["results"] == [{"symbol": "NVDA", "outcome": "SELL"}]
    assert got["signals"][0]["action"] == "SELL"


def test_page_has_dry_run_note():
    assert 'id="sigNote"' in dashboard.PAGE and "come from a dry run" in dashboard.PAGE
