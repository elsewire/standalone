"""Run only on a disposable local stack. Restarts the messaging process."""
import argparse
import os
from pathlib import Path
import subprocess as sp
import tempfile
import time
from urllib.request import build_opener, ProxyHandler

compose = ["docker", "compose"]
LAB_QUOTA_BYTES = 300_000
gateway = "http://127.0.0.1:" + os.getenv("EW_PORT", "18080")
mailbox = "http://127.0.0.1:" + os.getenv("EW_MAIL_PORT", "18025")
opener = build_opener(ProxyHandler({}))


def snapshot(output):
    sp.run([*compose, "logs", "--no-color"], stdout=output, check=True)
    for service in ["identity", "messaging", "core"]:
        sp.run([*compose, "exec", "-T", "gateway", "wget", "-T", "3", "-qO-",
                f"http://{service}:9090/metrics"], stdout=output, check=True)


def ready():
    for _ in range(40):
        try:
            with opener.open(gateway + "/healthz", timeout=2) as res:
                if res.status == 200:
                    return
        except OSError:
            pass
        time.sleep(0.5)
    raise RuntimeError("Gateway failed to start")


def verify(quota=None):
    ready()
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "telemetry"
        command = [os.environ["EW_EXCHANGE"], gateway, mailbox, "--pause", "--logs", str(path), "--capture"]
        if quota is not None:
            command.extend(["--quota-bytes", str(quota)])
        with sp.Popen(command, stdin=sp.PIPE, stdout=sp.PIPE, text=True) as test:
            try:
                for line in test.stdout:
                    if line.strip() == "CAPTURE":
                        with path.open("ab") as out:
                            snapshot(out)
                        test.stdin.write("\n")
                        test.stdin.flush()
                        continue
                    if line.strip() != "RESTART":
                        print(line.rstrip(), flush=True)
                        continue
                    with path.open("wb") as out:
                        snapshot(out)
                        sp.run([*compose, "restart", "messaging"], check=True)
                        for _ in range(30):
                            if sp.run([*compose, "exec", "-T", "gateway", "wget", "-T", "2",
                                       "-qO-", "http://messaging:9090/healthz"],
                                      stdout=sp.DEVNULL).returncode == 0:
                                break
                            time.sleep(0.5)
                        else:
                            raise RuntimeError("Messaging restart failed")
                        snapshot(out)
                    test.stdin.write("\n")
                    test.stdin.flush()
                if test.wait(timeout=10):
                    raise RuntimeError("Exchange failed")
            finally:
                if test.poll() is None:
                    test.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--community", action="store_true",
                        help="also check group and channel roles with three more test accounts")
    parser.add_argument("--check-quota", action="store_true",
                        help=f"test a fresh {LAB_QUOTA_BYTES}-byte lab quota")
    args = parser.parse_args()
    if args.check_quota and os.getenv("EW_MEDIA_QUOTA_BYTES") != str(LAB_QUOTA_BYTES):
        parser.error(f"Set EW_MEDIA_QUOTA_BYTES={LAB_QUOTA_BYTES} before starting a fresh lab")
    verify(LAB_QUOTA_BYTES if args.check_quota else None)
    if args.community:
        sp.run([os.environ["EW_EXCHANGE"], gateway, mailbox, "--community"],
               check=True, timeout=180)
