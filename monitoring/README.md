# Local monitoring

This optional Compose overlay is for an isolated development instance with synthetic accounts. Grafana provides a read-only dashboard at `http://127.0.0.1:13000/d/ew-awakening`. All users on the host can view it. Use a private test host. Keep the listener on loopback and never publish the management ports.

## Start and verify

Start the base services first. In the same standalone directory and shell, keep the same project name, state directory, binary directory and user settings. Set `EW_GRAFANA_PORT` to an available loopback port if necessary.

```sh
docker compose -f compose.yaml -f monitoring.yaml config --quiet
docker compose -f compose.yaml -f monitoring.yaml up -d vm loki grafana alert-sink vmalert
docker compose -f compose.yaml -f monitoring.yaml exec -T alert-sink python -B /monitor/smoke.py
```

The check waits for four healthy scrape jobs, the exact application metric set, the dashboard and both data sources. Collection, evaluation and dashboard refresh use ten-second intervals. It activates a synthetic gauge for 30 seconds from inside the receiver container. VictoriaMetrics collects the gauge and vmalert sends a local webhook. The check requires a fresh firing event in Loki after activation. It never contacts an operator or an external notification service.

To exercise the dashboard, register synthetic accounts and exchange messages after at least two scrape intervals. Inspect the five-minute request, registration, message and latency panels. Empty latency panels are expected until there are accepted sends and delivery confirmations. Offline time contributes to delivery delay.

## Data boundary

- VictoriaMetrics collects only the fixed application counters in `scrape.yaml` and the test gauge. Only the metric name, static scrape job and target survive application metric relabeling. The collector also produces its own scrape health and timing series.
- Loki receives only fixed messages for the synthetic route and for failed service scrapes. The receiver discards annotations, URLs and arbitrary labels. There is no Docker socket, host log collection or application payload logging.
- Only Grafana publishes a host port. Internal storage and notification APIs are unauthenticated. Keep untrusted containers off these networks. Do not mount credentials or real mailboxes into this stack.
- Data is kept in bounded memory-backed filesystems. Storage resets when the respective containers stop. The one-day retention settings are upper targets for short tests. Volume exhaustion can interrupt collection sooner.

## Respond to problems

If the scrape indicator drops for 30 seconds, check the affected service's private health endpoint and its database. Confirm network membership and target names. When all series disappear, inspect the collector first. Check code delivery and throttling separately when registrations fail. Compare retries and acceptance latency with recipient catch-up before investigating delivery delays.

If the synthetic check times out, inspect the service status and the affected container's startup diagnostics privately. Check Loki readiness, the test gauge and the evaluator's notification failures. Re-run the check after correcting configuration. A successful check covers the local route only. Set public thresholds and verify an on-call route independently before release.

Run the receiver's offline rejection and redaction tests from this directory with `python3 -B -m unittest -v test_sink` using Python 3.11 or newer.

## Stop just the overlay

```sh
docker compose -f compose.yaml -f monitoring.yaml stop vmalert alert-sink grafana loki vm
docker compose -f compose.yaml -f monitoring.yaml rm -f vmalert alert-sink grafana loki vm
```

The base application and PostgreSQL volume stay in place. The project networks can be removed with the rest of the test project during its normal teardown.
