"""Smoke-test the web back end: start it on a free port and hit the main routes."""
import socket
import threading
import time

import pytest
import requests

uvicorn = pytest.importorskip("uvicorn")


@pytest.fixture(scope="module")
def base():
    import os
    os.environ["RIS_LIVE"] = "0"                       # no network fetch in tests
    from server.api import app
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            requests.get(url, timeout=1); break
        except requests.ConnectionError:
            time.sleep(0.1)
    yield url
    srv.should_exit = True


def test_pages_and_static(base):
    r = requests.get(base + "/r/anything")              # single-page app fallback
    assert r.ok and "Reservoir Intelligence" in r.text
    assert requests.get(base + "/static/app.js").ok
    assert requests.get(base + "/static/app.js").headers["cache-control"] == "no-cache"


def test_api(base):
    assert requests.get(base + "/api/benchmark").ok
    assert requests.get(base + "/api/search", params={"q": "Hirakud"}).json()
    dams = requests.get(base + "/api/india/dams").json()           # map default: 10 km2+ with an outline, plus analysed
    assert 200 < dams["summary"]["total_dams"] < 1000 and len(dams["geojson"]["features"]) == dams["summary"]["total_dams"]
    every = requests.get(base + "/api/india/dams", params={"scope": "all"}).json()
    assert every["summary"]["total_dams"] > 7000
    assert requests.get(base + "/static/geo/india_states.geojson").ok
    rows = requests.get(base + "/api/reservoirs").json()
    assert isinstance(rows, (list, dict))
    assert requests.get(base + "/api/r/gdw-does-not-exist").status_code >= 400
    lv = requests.get(base + "/api/r/gdw-336/live").json()
    assert "available" in lv
