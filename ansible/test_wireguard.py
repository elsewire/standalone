"""Offline regression tests using synthetic host observations."""

import json
from pathlib import Path
import unittest

from wireguard import check


def snapshot():
    data = json.loads(Path(__file__).with_name("wireguard.example.json").read_text())
    for name in ("core", "messaging"):
        data[name]["handshake_epoch"] = 900
    return data


class ReadinessTests(unittest.TestCase):
    def test_matching_snapshots(self):
        check(snapshot(), 1000)

    def test_wrong_peer_path_age_and_tls(self):
        for section, field, value in (
            ("core", "peer_sha256", "0" * 64),
            ("core", "route_interface", "eth0"),
            ("core", "allowed_ips", ["0.0.0.0/0"]),
            ("messaging", "handshake_epoch", 819),
            ("messaging", "handshake_epoch", 1001),
            ("messaging_tls", "certificate_dns", ["wrong.test"]),
            ("messaging_tls", "client_certificate_required", False),
            ("postgres_tls", "resolved_address", "10.70.0.2"),
            ("postgres_tls", "sslmode", "prefer"),
        ):
            with self.subTest(section=section, field=field):
                data = snapshot()
                data[section][field] = value
                with self.assertRaises(ValueError):
                    check(data, 1000)
