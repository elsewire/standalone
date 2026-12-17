# Back up and restore a local instance

This drill uses the [single-host lab](README.md#start) with PostgreSQL 18, the bundled object store and the original Compose file. It requires downtime. Pause bots, clients and other writers for the entire drill. Never run two copies of the same instance at once.

Keep the original checkout, binaries, project name, user IDs, instance name, origin, ports, passkey settings and media limits. Use the same values for the restore except for the project name and state path. Work from the **original** Standalone checkout with the same exports and local Docker Engine. Stop at the first error.

## Capture one recovery point

Use a private directory on encrypted storage outside `EW_STATE` and the checkouts. The following example assumes the parent already exists. The archive contains the instance keys, including the TOTP key, service credentials and all uploaded files. Treat the dumps and archive as sensitive as the live instance.

```sh
backup="/path/to/private/backups/$(date -u +%Y%m%dT%H%M%SZ)"
(
  set -eu
  umask 077
  mkdir -m 700 -- "$backup"
  docker compose stop --timeout 90 gateway core identity messaging mailpit objects
  for db in identity messaging; do
    docker compose exec -T db pg_dump -U "$db" -d "$db" -Fc > "$backup/$db.dump"
  done
  tar --sparse -C "$EW_STATE" -cf "$backup/state.tar" .
  (cd "$backup" && sha256sum identity.dump messaging.dump state.tar > SHA256SUMS)
  docker compose stop db
)
```

Stopping all writers before the first dump keeps the two databases consistent with each other and the files. Check that the object store shut down cleanly. If a command failed or a writer remained active, discard that recovery point and retry in a new directory. Keep an encrypted, independently protected copy of the complete set and settings. Checksums only detect accidental changes.

## Restore to a new project

Use trusted backups only. Keep the original project stopped and its volume intact. Choose a fresh private path outside the backup. In the **same shell**, save the original settings and select a new project. Never run `init.sh` during recovery.

```sh
original_project="$COMPOSE_PROJECT_NAME"
original_state="$EW_STATE"
export COMPOSE_PROJECT_NAME="elsewire-restore-$(openssl rand -hex 8)"
export EW_STATE="/path/to/private/restored-state"
(
  set -eu
  (cd "$backup" && sha256sum --strict -c SHA256SUMS)
  containers=$(docker compose ps -aq)
  volumes=$(docker volume ls -q --filter "name=^${COMPOSE_PROJECT_NAME}_pg$")
  test -z "$containers$volumes"
  mkdir -m 700 -- "$EW_STATE"
  tar -C "$EW_STATE" -xpf "$backup/state.tar"
  docker compose up -d --wait --pull never db
  for db in identity messaging; do
    docker compose exec -T db pg_restore -U "$db" -d "$db" \
      --no-owner --single-transaction < "$backup/$db.dump"
    docker compose exec -T db psql -U "$db" -d "$db" -Atc 'SELECT * FROM elsewire_schema'
  done
)
```

The empty volume runs the original bootstrap SQL to recreate the logins and databases. Each restore runs as its matching database owner. For 0.9.0 and 1.0.0, confirm `identity|3` and `messaging|5` before starting any other services. If either restore failed, leave the gateway offline. Diagnose the failure and retry with a new project, volume and state path.

```sh
docker compose up -d --wait --pull never &&
  curl --fail "http://127.0.0.1:${EW_PORT:-18080}/healthz"
```

Verify a known test account, a fresh authenticator code, an existing session, a conversation and a file downloaded by its recipient. Compare the bytes against a known copy. The gateway health check alone cannot establish recovery. Mailpit messages, device-local Secret Chat keys and in-flight calls are outside this backup.

## End the drill

Test actions on the restored copy do not carry back to the original. Record the test project and private state path for controlled disposal, then stop the copy before restarting the original.

```sh
docker compose down --timeout 90 &&
  export COMPOSE_PROJECT_NAME="$original_project" EW_STATE="$original_state" &&
  docker compose up -d --wait --pull never &&
  curl --fail "http://127.0.0.1:${EW_PORT:-18080}/healthz"
```

For actual data loss, keep the old instance offline and save the recovered project settings instead. Recovery loses writes made after the snapshot and can restore revoked sessions, old bot credentials and previously deleted data. Review those changes and reconcile bot offsets before reconnecting clients or pollers.
