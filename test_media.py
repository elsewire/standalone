"""Offline storage setup and migration checks."""

import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import unittest


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.media = self.state / "media"
        (self.state / "messaging").mkdir()
        (self.state / "messaging/database").touch()

    def provision(self, **env):
        return sp.run(["./init-media.sh"], capture_output=True, text=True,
                      env=dict(os.environ, EW_STATE=str(self.state)) | env)

    def test_provision_is_private_and_never_replaces_existing_state(self):
        self.assertEqual(self.provision().returncode, 0)
        for item in [self.media, *self.media.rglob("*")]:
            self.assertEqual(item.stat().st_mode & 0o077, 0)
        identity, = json.loads((self.media / "s3.json").read_text())["identities"]
        self.assertEqual(set(identity["actions"]), {"Read:elsewire", "Write:elsewire"})
        credentials, = identity["credentials"]
        self.assertNotEqual(self.provision().returncode, 0)
        # Keep key values out of assertion failure messages.
        for key, file in (("accessKey", "access"), ("secretKey", "secret")):
            value = (self.media / "client" / file).read_text().strip()
            self.assertTrue(value and credentials[key] == value)

    def test_refuse_relative_or_uninitialized_state(self):
        self.assertIn("absolute EW_STATE", self.provision(EW_STATE=".").stderr)
        (self.state / "messaging/database").unlink()
        self.assertNotEqual(self.provision().returncode, 0)
        self.assertFalse(self.media.exists())

    def test_refuse_broken_symlink(self):
        self.media.symlink_to("missing")
        self.assertNotEqual(self.provision().returncode, 0)
        self.assertTrue(self.media.is_symlink())

    def test_failed_key_generation_leaves_no_partial_storage(self):
        openssl = self.state / "openssl"
        openssl.write_text("#!/bin/sh\nexit 1\n")
        openssl.chmod(0o700)
        self.assertNotEqual(self.provision(PATH=f"{self.state}:{os.environ['PATH']}").returncode, 0)
        self.assertFalse(self.media.exists())
        self.assertEqual(list(self.state.glob(".media.*")), [])
