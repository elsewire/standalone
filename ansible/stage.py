"""Check an existing local lab and generate a non-secret Compose override."""

import hashlib
import json
import os
from pathlib import Path
import stat


def require(condition, reason):
    if not condition:
        raise SystemExit(reason)


def check_path(path, *, directory=False, private=False):
    require(path.is_absolute() and path.resolve() == path, "Use canonical absolute paths")
    try:
        info = path.lstat()
    except OSError:
        raise SystemExit(f"Missing staged component: {path.name}") from None
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    require(kind(info.st_mode) and info.st_uid == os.getuid(), f"Unexpected type or owner: {path.name}")
    require(not info.st_mode & (0o077 if private else 0o022), f"Unsafe permissions: {path.name}")
    if not directory:
        require(info.st_size > 0, f"Empty file: {path.name}")


def artifact_override(path):
    # A bind mount can still refer to the old inode after atomic replacement.
    # A changed label lets Compose recreate just the affected service.
    with path.open("rb") as artifact:
        digest = hashlib.file_digest(artifact, "sha256").hexdigest()
    return {"labels": {"org.elsewire.artifact": digest}}


def main():
    require(os.getuid() != 0, "Run this playbook as the unprivileged lab owner")
    for key, value in (("EW_UID", os.getuid()), ("EW_GID", os.getgid())):
        require(os.environ.get(key) == str(value), "EW_UID and EW_GID must match the current user")
    require(not os.getenv("DOCKER_CONTEXT") and not os.getenv("DOCKER_HOST"),
            "Unset Docker context and host overrides for the local playbook")
    require(not os.getenv("COMPOSE_FILE") and not os.getenv("COMPOSE_REMOVE_ORPHANS"),
            "Use the base stack without overlays or orphan removal")
    require(not os.getenv("EW_MESSAGING_URL"), "Single-host mode uses the local Messaging endpoint")
    state = Path(os.getenv("EW_STATE", ""))
    binaries = Path(os.getenv("EW_BIN", ""))
    check_path(state, directory=True, private=True)
    check_path(binaries, directory=True)
    for folder in ("keys", "core", "identity", "messaging", "media", "media/client", "media/data"):
        check_path(state / folder, directory=True, private=True)
    check_path(state / "identity" / "totp.key", private=True)
    for name in ("init.sql", "postgres"):
        check_path(state / "keys" / name)
    for name in ("s3.json", "client/access", "client/secret"):
        check_path(state / "media" / name, private=True)
    services = {
        "objects": artifact_override(Path("objects.sh")),
        "gateway": artifact_override(Path("Caddyfile")),
    }
    for service in ("core", "identity", "messaging"):
        for name in ("key.pem", "cert.pem", "ca.pem"):
            check_path(state / service / name, private=True)
        if service != "core":
            check_path(state / service / "database", private=True)
        binary = binaries / f"server-{service}"
        check_path(binary)
        require(os.access(binary, os.X_OK), f"Not executable: {binary.name}")
        services[service] = artifact_override(binary)
    print(json.dumps({"services": services}))


if __name__ == "__main__":
    main()
