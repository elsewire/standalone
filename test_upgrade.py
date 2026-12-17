"""Offline publication and upgrade regressions. No containers are started."""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch

import upgrade


class PublicationTests(unittest.TestCase):
    def test_partial_build_is_not_published_and_live_set_cannot_be_replaced(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            cargo = root / "cargo"
            cargo.write_text("""#!/bin/sh
set -eu
name=$(basename "$(dirname "$5")")
if [ "$name" = "${FAIL:-}" ]; then exit 1; fi
mkdir -p "$CARGO_TARGET_DIR/release"
echo "$name" > "$CARGO_TARGET_DIR/release/$name"
""")
            cargo.chmod(0o755)
            dest = root / "release"
            dest.mkdir()
            env = dict(os.environ, PATH=work + ":" + os.environ["PATH"], EW_BIN=str(dest),
                       CARGO_TARGET_DIR=str(root / "target"))

            def build(**extra):
                return sp.run(["./build.sh"], env=env | extra, capture_output=True, text=True)

            failed = build(FAIL="server-messaging")
            self.assertNotEqual(failed.returncode, 0)
            self.assertEqual(list(dest.iterdir()), [])
            self.assertEqual(list(root.glob(".elsewire-build.*")), [])
            success = build()
            self.assertEqual(success.returncode, 0, success.stderr)
            for service in upgrade.SERVICES:
                artifact = dest / f"server-{service}"
                self.assertEqual(artifact.read_text(), artifact.name + "\n")
                self.assertTrue(os.access(artifact, os.X_OK))
            self.assertIn("fresh EW_BIN", build().stderr)
            self.assertEqual((dest / "server-core").read_text(), "server-core\n")


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "COMPOSE_PROJECT_NAME": "elsewire-example", "EW_BIN": "/old",
            "EW_STATE": "/state", "COMPOSE_FILE": "compose.yaml:verify.yaml",
        }, clear=True))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.run = self.enterContext(patch("upgrade.sp.run"))
        self.output = self.enterContext(patch("upgrade.sp.check_output"))

    def live(self, binaries, status="healthy", *, writable_media=False, published=True, **changed):
        rows = []
        config = {}
        values = {
            "EW_INSTANCE": "elsewire.test",
            "EW_PUBLIC_ORIGIN": "http://127.0.0.1:18080",
            "EW_PASSKEY_RP_ID": "",
            "EW_ANDROID_ORIGIN": "",
            "EW_MEDIA_FILE_BYTES": "2000000000",
            "EW_MEDIA_QUOTA_BYTES": "50000000000",
            "EW_MESSAGING_URL": "https://messaging:8080",
        }
        for service in upgrade.SERVICES:
            mounts = [
                {"Destination": "/srv/service", "Source": f"{binaries}/server-{service}", "RW": False},
                {"Destination": "/config", "Source": f"/state/{service}", "RW": False},
            ]
            if service == "messaging":
                mounts.append({"Destination": "/media", "Source": "/state/media/client", "RW": writable_media})
            keys = upgrade.SETTINGS[service]
            config[service] = {"environment": {k: changed.get(k, values[k]) for k in keys}}
            settings = [json.dumps(f"{k}={values[k]}") for k in keys]
            rows.append("\t".join([service, status, json.dumps(mounts), *settings]))
        bindings = []
        for service, key, target, port in (("gateway", "EW_PORT", 8080, "18080"),
                                            ("mailpit", "EW_MAIL_PORT", 8025, "18025")):
            config[service] = {"ports": [{"host_ip": "127.0.0.1", "target": target,
                                          "published": changed.get(key, port)}]}
            if published and status == "healthy":
                bindings.append(f"127.0.0.1:{port}\n")
        return ["a\nb\nc\n", json.dumps({"services": config}), "\n".join(rows), *bindings]

    def deployments(self):
        return [call.kwargs["env"]["EW_BIN"] for call in self.run.call_args_list
                if "up" in call.args[0]]

    def test_migration_opens_gateway_last(self):
        self.output.side_effect = self.live("/old") + self.live("/new", published=False) + self.live("/new")
        upgrade.upgrade("/new", migrate_schema=True)
        calls = [c.args[0] for c in self.run.call_args_list
                 if {"stop", "up"}.intersection(c.args[0])]
        self.assertEqual(len(calls), 4)
        self.assertEqual(calls[0][-2:], ["stop", "gateway"])
        self.assertEqual(calls[1][-4:], ["stop", "core", "identity", "messaging"])
        self.assertEqual(calls[2][-3:], list(upgrade.SERVICES))
        self.assertIn("--wait", calls[2])
        self.assertEqual(calls[3][-1], "gateway")
        self.assertIn("--force-recreate", calls[3])

    def test_failed_migration_never_starts_older_binaries(self):
        self.output.side_effect = self.live("/old") + self.live("/new", "unhealthy")
        with self.assertRaisesRegex(RuntimeError, "Gateway stopped"):
            upgrade.upgrade("/new", migrate_schema=True)
        self.assertEqual(self.deployments(), ["/new"])
        self.assertEqual(self.run.call_args.args[0][-2:], ["stop", "gateway"])

    def test_migration_keeps_gateway_closed_on_wrong_mount(self):
        self.output.side_effect = self.live("/old") + self.live("/other")
        with self.assertRaisesRegex(RuntimeError, "Gateway stopped"):
            upgrade.upgrade("/new", migrate_schema=True)
        self.assertFalse(any("up" in c.args[0] and "gateway" in c.args[0]
                             for c in self.run.call_args_list))

    def test_failed_post_open_check_closes_gateway_without_downgrade(self):
        self.output.side_effect = self.live("/old") + self.live("/new", published=False) + self.live("/other")
        with self.assertRaisesRegex(RuntimeError, "Gateway stopped"):
            upgrade.upgrade("/new", migrate_schema=True)
        self.assertEqual(self.deployments(), ["/new", "/new"])
        self.assertEqual(self.run.call_args.args[0][-2:], ["stop", "gateway"])

    def test_rejects_mismatched_object_credentials(self):
        ids, config, rows = self.live("/old", published=False)
        self.output.side_effect = [ids, config, rows.replace("/state/media/client", "/other/media/client")]
        with self.assertRaises(RuntimeError):
            upgrade.upgrade("/new")
        self.assertEqual(self.deployments(), [])

    def test_rejects_writable_object_credentials(self):
        self.output.side_effect = self.live("/old", writable_media=True)
        with self.assertRaises(RuntimeError):
            upgrade.upgrade("/new")
        self.assertEqual(self.deployments(), [])

    def test_upgrade_verifies_mounts_and_limits_changes_to_servers(self):
        self.output.side_effect = self.live("/old") + self.live("/new")
        upgrade.upgrade("/new")
        self.assertEqual(self.deployments(), ["/new"])
        command = next(call.args[0] for call in self.run.call_args_list if "up" in call.args[0])
        self.assertEqual(command[-3:], list(upgrade.SERVICES))
        for flag in ("--no-deps", "--wait", "verify.yaml", "never"):
            self.assertIn(flag, command)

    def test_wrong_project_overlay_or_live_directory_never_deploys(self):
        for key, value in (("COMPOSE_PROJECT_NAME", ""), ("COMPOSE_FILE", "other.yaml")):
            with patch.dict(os.environ, {key: value}), self.assertRaises(ValueError):
                upgrade.upgrade("/new")
        self.run.assert_not_called()
        self.output.side_effect = self.live("/other")
        with self.assertRaisesRegex(RuntimeError, "active EW_BIN"):
            upgrade.upgrade("/new")
        self.assertEqual(self.deployments(), [])

    def test_setting_changes_are_rejected_before_switching(self):
        for key in ("EW_INSTANCE", "EW_PUBLIC_ORIGIN", "EW_PASSKEY_RP_ID", "EW_ANDROID_ORIGIN",
                    "EW_MEDIA_FILE_BYTES", "EW_MEDIA_QUOTA_BYTES", "EW_MESSAGING_URL"):
            with self.subTest(key=key):
                self.output.side_effect = self.live("/old", **{key: "changed"})
                with self.assertRaisesRegex(RuntimeError, key):
                    upgrade.upgrade("/new", migrate_schema=True)
                self.assertFalse(any("stop" in c.args[0] for c in self.run.call_args_list))
                self.assertEqual(self.deployments(), [])

    def test_missing_live_setting_is_not_equivalent_to_empty(self):
        ids, config, rows = self.live("/old", published=False)
        self.output.side_effect = [ids, config, rows.replace('\t"EW_ANDROID_ORIGIN="', '')]
        with self.assertRaisesRegex(RuntimeError, "EW_ANDROID_ORIGIN"):
            upgrade.upgrade("/new")
        self.assertEqual(self.deployments(), [])

    def test_port_changes_are_rejected_even_when_public_origin_matches(self):
        for key in ("EW_PORT", "EW_MAIL_PORT"):
            with self.subTest(key=key):
                self.output.side_effect = self.live("/old", **{key: "18081"})
                with self.assertRaisesRegex(RuntimeError, key):
                    upgrade.upgrade("/new", migrate_schema=True)
                self.assertFalse(any("stop" in c.args[0] for c in self.run.call_args_list))
                self.assertEqual(self.deployments(), [])

    def test_unhealthy_target_restores_and_checks_original_binaries(self):
        self.output.side_effect = self.live("/old") + self.live("/new", "unhealthy") + self.live("/old")
        with self.assertRaisesRegex(RuntimeError, "restored and healthy"):
            upgrade.upgrade("/new")
        self.assertEqual(self.deployments(), ["/new", "/old"])

    def test_timeout_and_failed_rollback_require_operator_recovery(self):
        self.output.side_effect = self.live("/old")

        def timeout(command, **kwargs):
            if "up" in command:
                raise sp.TimeoutExpired(command, 120)

        self.run.side_effect = timeout
        with self.assertRaisesRegex(RuntimeError, "Recovery unverified"):
            upgrade.upgrade("/new")
        self.assertEqual(self.deployments(), ["/new", "/old"])
