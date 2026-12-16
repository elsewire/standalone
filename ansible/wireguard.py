"""Check an operator's redacted split-host snapshot without touching the network."""

import ipaddress
import json
from pathlib import Path
import re
import sys
import time

TUNNEL_NETWORKS = tuple(map(ipaddress.ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7",
)))


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check(snapshot, now):
    core, messaging = snapshot["core"], snapshot["messaging"]
    addresses = [ipaddress.ip_address(peer["address"]) for peer in (core, messaging)]
    require(addresses[0].version == addresses[1].version and addresses[0] != addresses[1],
            "Tunnel addresses must be distinct and use one IP family")
    require(core["public_sha256"] != messaging["public_sha256"], "Duplicate WireGuard identity")
    for local, remote, destination in ((core, messaging, addresses[1]), (messaging, core, addresses[0])):
        require(any(destination in net for net in TUNNEL_NETWORKS), "Require RFC1918 or ULA addresses")
        require(re.fullmatch("[0-9a-f]{64}", local["public_sha256"])
                and local["peer_sha256"] == remote["public_sha256"], "Peer fingerprint mismatch")
        require(local["allowed_ips"] == [f"{destination}/{destination.max_prefixlen}"],
                "AllowedIPs must contain only the opposite host route")
        require(local["route_interface"] == local["wireguard_interface"]
                and re.fullmatch("[a-zA-Z0-9_.-]{1,15}", local["wireguard_interface"]),
                "Peer traffic must use the recorded WireGuard interface")
        handshake = local["handshake_epoch"]
        require(type(handshake) is int and 0 <= now - handshake <= 180,
                "Handshake snapshot is stale or in the future")
    for service, destination in (("messaging_tls", addresses[1]), ("postgres_tls", addresses[0])):
        record = snapshot[service]
        require(ipaddress.ip_address(record["resolved_address"]) == destination,
                "Service address does not match the tunnel destination")
        require(record["hostname"] in record["certificate_dns"]
                and isinstance(record["certificate_dns"], list)
                and re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", record["hostname"]),
                "Require a matching exact certificate DNS name")
    require(snapshot["messaging_tls"]["client_certificate_required"] is True,
            "Messaging must require a Core client certificate")
    require(snapshot["postgres_tls"]["sslmode"] == "verify-full",
            "The remote PostgreSQL connection must verify the server identity")


if __name__ == "__main__":
    try:
        path = Path(sys.argv[1])
        if not path.is_absolute() or not path.is_file() or path.stat().st_size > 16384:
            raise OSError
        check(json.loads(path.read_text()), int(time.time()))
    except (OSError, KeyError, TypeError, IndexError, ValueError):
        # Parsing errors can contain arbitrary evidence fields.
        raise SystemExit("Split-host evidence rejected. Review the documented offline checks.") from None
    print("WireGuard and TLS evidence is internally consistent. Live reachability remains unverified.")
