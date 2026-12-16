"""Check key provisioning without exposing key material to test output."""
import os
from pathlib import Path
import subprocess as sp
import tempfile
import unittest


class AuthStorage(unittest.TestCase):
    def test_atomic_install_and_preservation(self):
        with tempfile.TemporaryDirectory() as state:
            folder = Path(state) / "identity"
            folder.mkdir()
            env = dict(os.environ, EW_STATE=state)
            cmd = ["./init-auth.sh"]
            self.assertNotEqual(sp.run(cmd, env=env, capture_output=True).returncode, 0)
            (folder / "database").touch()
            workers = [sp.Popen(cmd, env=env, stderr=sp.DEVNULL) for _ in range(3)]
            self.assertEqual(sum(p.wait() == 0 for p in workers), 1)
            key = folder / "totp.key"
            data = key.read_bytes()
            self.assertEqual(key.stat().st_mode & 0o777, 0o600)
            self.assertTrue(len(data) == 65 and len(bytes.fromhex(data.decode())) == 32)
            self.assertNotEqual(sp.run(cmd, env=env, capture_output=True).returncode, 0)
            self.assertTrue(key.read_bytes() == data)
            self.assertFalse(list(folder.glob(".totp.*")))
