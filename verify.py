"""Run only on a disposable local stack. Restarts the messaging process."""
import os
from pathlib import Path
import subprocess as sp
import tempfile
import time
from urllib.request import build_opener, ProxyHandler

compose = ["docker", "compose"]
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


def verify():
    ready()
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "telemetry"
        with sp.Popen([os.environ["EW_EXCHANGE"], gateway, mailbox, "--pause", "--logs", str(path), "--capture"],
                      stdin=sp.PIPE, stdout=sp.PIPE, text=True) as test:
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
    verify()
