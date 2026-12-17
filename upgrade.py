"""Upgrade a running lab. Use --migrate with a verified backup for schema changes."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys

DOCKER = ["docker", "--host", "unix:///var/run/docker.sock"]
SERVICES = ("identity", "messaging", "core")
# A switch must preserve the instance's client settings, even if a new shell
# silently falls back to Compose defaults. Inspect only non-secret fields.
SETTINGS = {
    "identity": ("EW_INSTANCE", "EW_PUBLIC_ORIGIN", "EW_PASSKEY_RP_ID", "EW_ANDROID_ORIGIN"),
    "messaging": ("EW_INSTANCE", "EW_MEDIA_FILE_BYTES", "EW_MEDIA_QUOTA_BYTES"),
    "core": ("EW_INSTANCE", "EW_MESSAGING_URL"),
}
ERRORS = (OSError, sp.SubprocessError, RuntimeError, ValueError, KeyboardInterrupt)


def compose_command():
    project = os.getenv("COMPOSE_PROJECT_NAME", "")
    if not re.fullmatch(r"elsewire-[a-z0-9][a-z0-9_-]*", project):
        raise ValueError("Select an existing elsewire- project")
    files = os.getenv("COMPOSE_FILE") or "compose.yaml"
    if files not in ("compose.yaml", "compose.yaml:verify.yaml"):
        raise ValueError("Use the base stack with only the optional verify overlay")
    command = [*DOCKER, "compose", "--env-file", "/dev/null", "-p", project]
    for name in files.split(":"):
        command.extend(["-f", name])
    return command


def preflight(compose, binaries):
    # Reuse the local playbook's ownership and permission checks. Overlay
    # selection is validated separately and passed explicitly to Compose.
    env = dict(os.environ, EW_BIN=binaries)
    env.pop("COMPOSE_FILE", None)
    sp.run([sys.executable, "-B", "ansible/stage.py"], env=env, stdout=sp.DEVNULL,
           check=True, timeout=30)
    sp.run([*compose, "config", "--quiet"], env=env, check=True, timeout=30)
    return env


def verify_servers(compose, env):
    ids = sp.check_output([*compose, "ps", "-q", *SERVICES], env=env, timeout=15, text=True).split()
    if len(ids) != len(SERVICES):
        raise RuntimeError("Expected one running container per server")
    config = json.loads(sp.check_output([*compose, "config", "--format", "json"],
                                       env=env, timeout=30, text=True))["services"]
    keys = " ".join(json.dumps(key) for key in sorted(set().union(*SETTINGS.values())))
    fields = ('{{index .Config.Labels "com.docker.compose.service"}}\t'
              '{{if .State.Health}}{{.State.Health.Status}}{{end}}\t{{json .Mounts}}'
              '{{range .Config.Env}}{{if eq (index (split . "=") 0) ' + keys + '}}'
              '\t{{json .}}{{end}}{{end}}')
    rows = sp.check_output([*DOCKER, "inspect", "--format", fields, *ids], env=env,
                           timeout=15, text=True)
    ready = set()
    state = Path(env["EW_STATE"])
    binaries = Path(env["EW_BIN"])
    for row in rows.splitlines():
        service, status, mounts, *settings = row.split("\t")
        if service not in SERVICES:
            raise RuntimeError("Unexpected server in the running deployment")
        active = dict(json.loads(item).split("=", 1) for item in settings)
        expected = config.get(service, {}).get("environment", {})
        for key in SETTINGS[service]:
            if key not in active or active[key] != expected.get(key):
                raise RuntimeError(f"{key} differs from the running deployment")
        sources = {m["Destination"]: m["Source"] for m in json.loads(mounts) if not m["RW"]}
        required = {"/srv/service": binaries / f"server-{service}", "/config": state / service}
        if service == "messaging":
            required["/media"] = state / "media/client"
        if status == "healthy" and all(sources.get(dst) == str(src) for dst, src in required.items()):
            ready.add(service)
    if ready != set(SERVICES):
        raise RuntimeError("Check server health and the active EW_BIN and EW_STATE paths")
    return config


def verify_live(compose, env):
    config = verify_servers(compose, env)
    # An explicit public origin can mask a changed loopback port. A migration
    # recreates the gateway, while the existing mailbox keeps its binding.
    for service, key in (("gateway", "EW_PORT"), ("mailpit", "EW_MAIL_PORT")):
        port, = config[service]["ports"]
        binding = sp.check_output([*compose, "port", service, str(port["target"])],
                                  env=env, timeout=15, text=True).strip()
        if binding != f"{port['host_ip']}:{port['published']}":
            raise RuntimeError(f"{key} differs from the running deployment")
    sp.run([*compose, "exec", "-T", "gateway", "wget", "-qO-", "-T", "3",
            "http://127.0.0.1:8080/healthz"], env=env, check=True, timeout=10, stdout=sp.DEVNULL)


def activate(compose, env):
    sp.run([*compose, "up", "-d", "--no-build", "--pull", "never", "--no-deps",
            "--wait", "--wait-timeout", "90", *SERVICES], env=env, check=True, timeout=120)
    verify_live(compose, env)


def migrate(compose, env):
    # A previous binary refuses a newer schema. Drain public traffic before
    # any migration and keep the gateway closed until all services are ready.
    command = [*compose, "up", "-d", "--no-build", "--pull", "never", "--no-deps",
               "--force-recreate", "--wait", "--wait-timeout", "90"]
    try:
        sp.run([*compose, "stop", "gateway"], env=env, check=True, timeout=60)
        sp.run([*compose, "stop", "core", "identity", "messaging"],
               env=env, check=True, timeout=90)
        sp.run([*command, *SERVICES], env=env, check=True, timeout=120)
        # Compose health alone cannot establish which binaries and state are mounted.
        verify_servers(compose, env)
        sp.run([*command, "gateway"], env=env, check=True, timeout=120)
        verify_live(compose, env)
    except ERRORS as error:
        try:
            sp.run([*compose, "stop", "gateway"], env=env, check=True, timeout=60)
        except ERRORS:
            raise RuntimeError("Migration failed. Check gateway isolation and restore the backup.") from None
        raise RuntimeError(
            "Migration failed. Gateway stopped. Inspect the services and restore the "
            "matching databases and state before starting older binaries."
        ) from error


def upgrade(candidate, *, migrate_schema=False):
    compose = compose_command()
    previous = preflight(compose, os.getenv("EW_BIN", ""))
    target = preflight(compose, candidate)
    if Path(candidate) == Path(previous["EW_BIN"]):
        raise ValueError("Use a new release directory")
    verify_live(compose, previous)
    if migrate_schema:
        migrate(compose, target)
        print(f"Migration healthy. Set EW_BIN to {candidate} for subsequent commands.")
        return
    try:
        activate(compose, target)
    except ERRORS as error:
        print(f"Upgrade failed ({error}). Restoring previous binaries.", file=sys.stderr)
        try:
            activate(compose, previous)
        except ERRORS as rollback:
            raise RuntimeError(f"Recovery unverified. Inspect the project immediately. {rollback}") from None
        raise RuntimeError("Previous release restored and healthy. Keep EW_BIN unchanged.") from None
    print(f"Upgrade healthy. Set EW_BIN to {candidate} for subsequent commands.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--migrate", action="store_true",
                        help="Stop traffic, apply schemas and recreate the gateway. "
                             "Requires a verified backup. No automatic downgrade.")
    parser.add_argument("candidate", help="absolute path to a fresh release directory")
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parent)
    if not os.getenv("EW_STATE"):
        raise SystemExit("Set EW_STATE to the current private state directory")
    # Lock the directory itself so a stale lock file cannot block recovery.
    fd = os.open(os.environ["EW_STATE"], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        upgrade(args.candidate, migrate_schema=args.migrate)
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        main()
    except ERRORS as error:
        raise SystemExit(str(error) or "Interrupted") from None
