"""Local read-only HTTP JSON API, so any app on this machine can use the data.

    kia-stats serve                      # http://127.0.0.1:8766
    curl http://127.0.0.1:8766/v1/status

Endpoints (GET): /healthz, /v1/status, /v1/all, /v1/summary,
                 /v1/history/daily?days=N, /v1/history/snapshots?limit=N
Endpoint (POST): /v1/refresh?force=1  (force is guarded by KIA_FORCE_MIN_MINUTES)

Binds to 127.0.0.1 by default. Binding to another address needs --allow-remote and
KIA_API_TOKEN, sent as `Authorization: Bearer <token>`. Cloud reads are cached for
KIA_CACHE_SECONDS (default 300) so apps cannot flood Kia's servers.
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .client import ForceTooSoon, KiaError, KiaStats

log = logging.getLogger(__name__)


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def make_handler(kia: KiaStats):
    token = kia.cfg.api_token
    max_age = kia.cfg.cache_seconds

    class Handler(BaseHTTPRequestHandler):
        server_version = "kia-connect-eu-stats"

        def log_message(self, fmt, *args):  # route to logging, not stderr
            log.info("%s %s", self.address_string(), fmt % args)

        def _send(self, code: int, body) -> None:
            data = json.dumps(body, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _authorized(self) -> bool:
            if not token:
                return True
            got = self.headers.get("Authorization", "")
            return hmac.compare_digest(got, f"Bearer {token}")

        def _route(self, method: str):
            if not self._authorized():
                return self._send(401, {"error": "unauthorized"})
            url = urlparse(self.path)
            q = {k: v[-1] for k, v in parse_qs(url.query).items()}
            try:
                if method == "GET" and url.path == "/healthz":
                    return self._send(200, {"ok": True})
                if method == "GET" and url.path == "/v1/status":
                    return self._send(200, kia.status(max_age))
                if method == "GET" and url.path == "/v1/all":
                    return self._send(200, kia.everything(max_age))
                if method == "GET" and url.path == "/v1/summary":
                    return self._send(200, kia.summary(max_age))
                if method == "GET" and url.path == "/v1/history/daily":
                    return self._send(200, kia.daily_history(int(q["days"]) if "days" in q else None))
                if method == "GET" and url.path == "/v1/history/snapshots":
                    return self._send(200, kia.snapshots(int(q["limit"]) if "limit" in q else None))
                if method == "POST" and url.path == "/v1/refresh":
                    if q.get("force") in ("1", "true"):
                        kia.force_refresh()
                    else:
                        kia.refresh()
                    return self._send(200, kia.status())
                return self._send(404, {"error": "not found"})
            except ForceTooSoon as exc:
                return self._send(429, {"error": str(exc)})
            except (KiaError, ValueError) as exc:
                return self._send(400 if isinstance(exc, ValueError) else 502, {"error": str(exc)})
            except Exception as exc:  # noqa: BLE001
                log.exception("request failed")
                return self._send(502, {"error": f"{type(exc).__name__}: {exc}"})

        def do_GET(self):  # noqa: N802
            self._route("GET")

        def do_POST(self):  # noqa: N802
            self._route("POST")

    return Handler


def serve(kia: KiaStats, host: str = "127.0.0.1", port: int = 8766, allow_remote: bool = False):
    if not _is_loopback(host):
        if not allow_remote:
            raise SystemExit(f"Refusing to bind to {host}: use --allow-remote to expose this on the network.")
        if not kia.cfg.api_token:
            raise SystemExit("Binding beyond localhost needs KIA_API_TOKEN set.")
    httpd = ThreadingHTTPServer((host, port), make_handler(kia))
    log.info("serving on http://%s:%s", host, port)
    return httpd
