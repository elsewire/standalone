"""Offline checks for the local notification boundary."""

import json
import unittest

from sink import encode


def notify(name, job, end="2100-01-01T00:00:00Z"):
    return encode(json.dumps([{
        "labels": {"job": job, "alertname": name, "instance": "omitted-marker"},
        "annotations": {"message": "omitted-marker"},
        "generatorURL": "omitted-marker",
        "endsAt": end,
    }]))


class SinkTests(unittest.TestCase):
    def test_only_fixed_output_survives(self):
        raw = notify("ElsewireTest", "route-test")
        self.assertNotIn(b"omitted-marker", raw)
        event = json.loads(raw)["streams"][0]
        self.assertEqual(event["stream"], {
            "job": "elsewire-alert", "service": "route-test", "status": "firing"
        })
        self.assertEqual(event["values"][0][1], "Synthetic notification")

    def test_firing_without_an_end_time(self):
        raw = encode(b'[{"labels":{"job":"core","alertname":"ElsewireScrapeDown"}}]')
        self.assertEqual(json.loads(raw)["streams"][0]["stream"]["status"], "firing")

    def test_resolution(self):
        event = json.loads(notify("ElsewireScrapeDown", "core", "2000-01-01T00:00:00Z"))
        self.assertEqual(event["streams"][0]["stream"]["status"], "resolved")

    def test_unknown_routes_and_bad_batches_fail_closed(self):
        for name, job in [("Unexpected", "route-test"), ("ElsewireTest", "identity"),
                          ("ElsewireScrapeDown", "untrusted")]:
            with self.assertRaises(ValueError):
                notify(name, job)
        for raw in [b"{}", b"[]", b"invalid", b"[1]", json.dumps([{}] * 17)]:
            with self.assertRaises(ValueError):
                encode(raw)
