"""A local Alertmanager-compatible sink that emits only fixed Loki events."""

import json
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.request import ProxyHandler, Request, build_opener

LOKI = "http://loki:3100/loki/api/v1/push"
HTTP = build_opener(ProxyHandler({}))
SERVICES = {"identity", "messaging", "core"}


def event(alert, now):
    """Project an incoming alert onto a finite set of safe labels and messages."""
    if not isinstance(alert, dict) or not isinstance(alert.get("labels"), dict):
        raise ValueError
    name = alert["labels"].get("alertname")
    job = alert["labels"].get("job")
    if name == "ElsewireTest" and job == "route-test":
        line = "Synthetic notification"
    elif name == "ElsewireScrapeDown" and job in SERVICES:
        line = "Service scrape failed"
    else:
        raise ValueError
    # Alertmanager permits a missing end time for firing notifications.
    ended = "endsAt" in alert and datetime.fromisoformat(alert["endsAt"]) <= now
    status = "resolved" if ended else "firing"
    return {"stream": {"job": "elsewire-alert", "service": job, "status": status},
            "values": [[str(time.time_ns()), line]]}


def encode(raw):
    alerts = json.loads(raw)
    if not isinstance(alerts, list) or not 1 <= len(alerts) <= 16:
        raise ValueError
    now = datetime.now(timezone.utc)
    return json.dumps({"streams": [event(item, now) for item in alerts]}).encode()


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # Even rejected paths and headers can contain confidential material.
        pass

    def send(self, code, payload=b""):
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if payload:
            self.wfile.write(payload)

    def do_GET(self):
        if self.path != "/metrics":
            return self.send(404)
        active = int(time.monotonic() < self.server.test_until)
        self.send(200, f"elsewire_test_active {active}\n".encode())

    def do_POST(self):
        if self.path == "/activate" and self.client_address[0] == "127.0.0.1":
            self.server.test_until = time.monotonic() + 30
            return self.send(204)
        if self.path != "/api/v2/alerts":
            return self.send(404)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 65536:
                return self.send(413)
            data = encode(self.rfile.read(length))
        except (ValueError, KeyError, TypeError, RecursionError):
            return self.send(400)
        request = Request(LOKI, data, {"Content-Type": "application/json"})
        try:
            with HTTP.open(request, timeout=3) as response:
                if response.status != 204:
                    return self.send(502)
        except OSError:
            return self.send(502)
        self.send(204)


if __name__ == "__main__":
    with HTTPServer(("0.0.0.0", 8080), Receiver) as server:
        server.test_until = 0
        server.serve_forever()
