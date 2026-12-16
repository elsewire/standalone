"""Exercise the local monitoring path from within the alert-sink container."""

import json
import time
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

HTTP = build_opener(ProxyHandler({}))
EXPECTED = {
    "core": ["requests", "requests_rejected", "requests_unavailable"],
    "identity": ["signup_success", "signup_failed", "code_sent", "code_failed"],
    "messaging": ["messages_accepted", "messages_retried", "messages_delivered",
                  "delivery_milliseconds", "acceptance_microseconds"],
}


def get(url, **params):
    if params:
        url += "?" + urlencode(params)
    with HTTP.open(url, timeout=4) as response:
        return json.load(response)


def wait_for(description, check, seconds=100):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if check():
                print(f"PASS {description}", flush=True)
                return
        except (OSError, KeyError, ValueError):
            pass
        time.sleep(2)
    raise SystemExit(f"FAIL {description} (timed out)")


def metrics_ready():
    url = "http://vm:8428/api/v1/query"
    rows = get(url, query='{__name__=~"elsewire_.+"}')["data"]["result"]
    expected = {(f"elsewire_{counter}_total", job, f"{job}:9090")
                for job, counters in EXPECTED.items() for counter in counters}
    expected.add(("elsewire_test_active", "route-test", "alert-sink:8080"))
    observed = set()
    for row in rows:
        metric = row["metric"]
        if set(metric) != {"__name__", "job", "instance"}:
            raise SystemExit("FAIL unexpected metric label")
        observed.add((metric["__name__"], metric["job"], metric["instance"]))
    if observed - expected:
        raise SystemExit("FAIL unexpected metric series")
    up = get(url, query='up{job=~"core|identity|messaging|route-test"}')["data"]["result"]
    return observed == expected and len(up) == 4 and all(float(row["value"][1]) == 1 for row in up)


def dashboard_ready():
    base = "http://grafana:3000/api"
    dashboard = get(base + "/dashboards/uid/ew-awakening")["dashboard"]
    sources = get(base + "/datasources")
    return len(dashboard["panels"]) >= 6 and {s["uid"] for s in sources} >= {"ew-vm", "ew-loki"}


def loki_ready():
    with HTTP.open("http://loki:3100/ready", timeout=3) as response:
        return response.status == 200


def received(start):
    streams = get("http://loki:3100/loki/api/v1/query_range",
                  query='{job="elsewire-alert",service="route-test",status="firing"}',
                  start=start, end=time.time_ns())["data"]["result"]
    return any(int(ts) >= start and line == "Synthetic notification"
               for stream in streams for ts, line in stream["values"])


if __name__ == "__main__":
    wait_for("four healthy scrapes and exact metric allowlist", metrics_ready)
    wait_for("Grafana dashboard and data sources", dashboard_ready)
    wait_for("Loki readiness", loki_ready)
    start = time.time_ns()
    with HTTP.open(Request("http://127.0.0.1:8080/activate", b""), timeout=3) as response:
        if response.status != 204:
            raise SystemExit("FAIL synthetic trigger")
    wait_for("fresh synthetic alert through vmalert and Loki", lambda: received(start), 55)
