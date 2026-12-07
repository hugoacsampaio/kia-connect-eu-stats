import json
import threading
import urllib.error
import urllib.request

import pytest

from kia_connect_eu_stats import ForceTooSoon, KiaStats
from kia_connect_eu_stats.config import load_config
from kia_connect_eu_stats.server import serve

from .conftest import fake_vehicle


class FakeVM:
    def __init__(self):
        self.vehicles = {"1": fake_vehicle()}
        self.token = None
        self.reads = 0
        self.forces = 0

    def check_and_refresh_token(self):
        return True

    def update_all_vehicles_with_cached_state(self):
        self.reads += 1

    def force_refresh_all_vehicles_states(self):
        self.forces += 1


@pytest.fixture
def kia(data_dir, memkeyring):
    k = KiaStats(load_config(data_dir))
    k._vm = FakeVM()
    return k


def test_status_and_cache(kia):
    assert kia.status()[0]["battery_pct"] == 50
    kia.status(max_age=300)
    assert kia._vm.reads == 1          # second read served from cache


def test_log_snapshot_writes_to_data_dir_only(kia, data_dir):
    result = kia.log_snapshot()
    assert result == {"cars": 1, "days_in_history": 3}
    assert (data_dir / "history" / "daily.json").exists()
    line = json.loads((data_dir / "history" / "snapshots.jsonl").read_text().splitlines()[0])
    assert line["battery_pct"] == 50 and "VIN" not in line
    assert kia.log_snapshot()["days_in_history"] == 3   # merged, not duplicated
    assert len(kia.snapshots()) == 2


def test_force_is_rate_limited(kia):
    kia.force_refresh(wait_s=0)
    with pytest.raises(ForceTooSoon):
        kia.force_refresh(wait_s=0)
    kia.force_refresh(override_interval=True, wait_s=0)
    assert kia._vm.forces == 2


def _get(url, token=None, method="GET"):
    req = urllib.request.Request(url, method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


@pytest.fixture
def server(kia):
    httpd = serve(kia, "127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", kia
    httpd.shutdown()


def test_server_endpoints(server):
    base, kia = server
    assert _get(base + "/healthz") == (200, {"ok": True})
    code, body = _get(base + "/v1/status")
    assert code == 200 and body[0]["battery_pct"] == 50
    assert _get(base + "/v1/summary")[1][0]["battery_capacity_kwh"] == 60.0
    assert _get(base + "/v1/nope")[0] == 404
    assert _get(base + "/v1/refresh?force=1", method="POST")[0] == 200
    assert _get(base + "/v1/refresh?force=1", method="POST")[0] == 429


def test_server_token(server):
    base, kia = server
    kia.cfg.api_token = None  # handler captured config at start; restart with a token
    httpd = serve(kia.__class__(kia.cfg.__class__(**{**kia.cfg.__dict__, "api_token": "t0k"})), "127.0.0.1", 0)
    httpd.RequestHandlerClass  # noqa: B018
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/healthz"
    assert _get(url)[0] == 401
    assert _get(url, token="t0k")[0] == 200
    httpd.shutdown()


def test_server_refuses_remote_bind(kia):
    with pytest.raises(SystemExit):
        serve(kia, "0.0.0.0", 0)
    with pytest.raises(SystemExit):
        serve(kia, "0.0.0.0", 0, allow_remote=True)   # no token
