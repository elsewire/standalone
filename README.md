# Elsewire Standalone

Self-host Elsewire 0.2.0 on Linux with Docker Compose. Sign up by email, find a profile and exchange messages and files across devices. This source preview includes a private S3-compatible store and a local test mailbox.

**Use synthetic accounts and files on a private host.** The operator can read messages and attachments. Anyone with local access to Mailpit can read verification codes. Keep the ports on loopback. This setup is for testing.

[Upgrade from 0.1.0](#upgrade-from-010) · [Build for Android](https://github.com/elsewire/android/tree/v0.2.0) · [Release notes and revisions](https://github.com/elsewire/standalone/releases/tag/v0.2.0)

## Start

The reference setup uses Ubuntu 26.04 x86_64, Docker Engine 29 with Compose 5, Git, curl, OpenSSL, Python 3.11+, Rust 1.100.1, a C compiler and `protoc` 3.21.12. Run as an ordinary user with access to the local Docker Engine.

Start in a new directory. Keep the six checkouts side by side. Stop if any command fails.

```sh
for repo in standalone protocol server-core server-identity server-messaging libelsewire; do
  git clone --branch v0.2.0 "https://github.com/elsewire/$repo.git" || break
done
cd standalone
```

Choose an unused project name starting with `elsewire-` and fresh state and binary paths. Keep these settings in the same shell for the steps below.

```sh
export COMPOSE_PROJECT_NAME=elsewire-lab
export EW_UID="$(id -u)" EW_GID="$(id -g)"
lab_root=$(cd .. && pwd -P)
export EW_STATE="$lab_root/lab-state" EW_BIN="$lab_root/lab-bin-0.2.0"
export EW_INSTANCE=elsewire.test
./init.sh
./build.sh
docker compose config -q
docker compose up -d --wait
curl --fail http://127.0.0.1:18080/healthz
```

`init.sh` creates a new private state directory and calls `init-media.sh` automatically. Keep this directory out of version control. It contains the development CA keys, service credentials and SeaweedFS data. Core presents a client certificate to the two private services. Recreate disposable labs before the 90-day service certificates expire.

PostgreSQL uses a project volume and two databases with separate logins. Bootstrap runs only on an empty volume. The `objects` service creates the private `elsewire` bucket. Only Messaging shares its internal network. Keep the same project, state directory, instance name and volume on restart.

The gateway health endpoint checks Core liveness. Use the [exchange test](#verify) to verify downstream services. For startup failures, check `docker compose ps -a`, confirm that ports 18080 and 18025 are free and check that `objects` can write to `$EW_STATE/media/data`.

## Connect two devices

For each Android emulator or dedicated USB debug device, replace `SERIAL` with its ID from `adb devices`.

```sh
adb -s SERIAL reverse tcp:18080 tcp:18080
```

1. Enter `http://127.0.0.1:18080` in the [Android client](https://github.com/elsewire/android/tree/v0.2.0). Register two test accounts with disposable passwords. Retrieve each code from [Mailpit](http://127.0.0.1:18025) on the host.
2. Find the other account by its exact username. Send a message, then tap the paperclip and choose a nonempty file. Media travels as a document without an inline preview.
3. Bring the other app to the foreground. Tap the attachment to save a copy. To check a new session, sign in to either account on another device and save the same file.
4. After testing, remove each mapping with `adb -s SERIAL reverse --remove tcp:18080`.

## Verify

On a disposable instance, enable the test overlay to give the gateway container access to internal health endpoints. Build the client harness in a separate target directory.

```sh
export COMPOSE_FILE=compose.yaml:verify.yaml
docker compose up -d --wait
cargo build --manifest-path ../libelsewire/Cargo.toml --locked --bin exchange --target-dir "$PWD/target"
export EW_EXCHANGE="$PWD/target/debug/exchange"
python3 verify.py
```

The test enrolls three synthetic accounts and retries a message and a two-chunk upload after lost acknowledgements. It restarts Messaging, downloads matching bytes through new sender and recipient sessions and checks that the third account gets `not_found`. It also checks offline recovery and scans captured logs and counters for test data.

- To test quota enforcement, export `EW_MEDIA_QUOTA_BYTES=300000` **before** starting a fresh lab. Run `python3 verify.py --check-quota` in place of the last command. A second upload exceeds the quota by one byte.
- To test throttling, wait at least 60 seconds without traffic and run `python3 limits.py` once. The ninth email challenge must fail.
- For dashboard and notification tests, see the [monitoring setup](monitoring/README.md).

## Upgrade from 0.1.0

This upgrade adds object storage and changes the Messaging schema. **Do not use `upgrade.py` for this migration.** Plan downtime and test recovery on a disposable copy first.

1. Pause all clients. From the 0.1.0 checkout with the original project and settings, run `docker compose stop`. Stop any separate Messaging deployment too. Confirm that no writers remain.
2. Back up the stopped PostgreSQL volume and the entire `EW_STATE` directory together. Preserve ownership and permissions. Keep the matching 0.1.0 configuration, binaries and project name. Verify the backup before proceeding.
3. Check out the six v0.2.0 repositories as in [Start](#start) in a new parent directory. In the new Standalone checkout, keep the original `COMPOSE_PROJECT_NAME`, `EW_STATE`, `EW_INSTANCE`, user IDs and ports. Confirm the project still points to the original database volume. Choose a fresh binary path. Skip `init.sh`.
4. Build the new servers and run `init-media.sh` **once** against the existing state. Start the entire stack so Compose creates the storage service and connects Messaging. Messaging applies the migration at startup.

```sh
export EW_BIN="$(cd .. && pwd -P)/lab-bin-0.2.0"
./build.sh &&
  ./init-media.sh &&
  docker compose config -q &&
  docker compose up -d --wait
```

If storage initialization succeeded but startup failed, inspect the services and retry the Compose steps only. Never replace an existing media directory.

Update **every client session before sending files**. Confirm that previous text conversations are intact, then exchange a file and check it from a second session. A 0.1.0 client can stop synchronizing on a message with an empty caption. Client snapshots also upgrade in one direction.

To return to 0.1.0, stop the new stack and restore the complete pre-upgrade recovery point with its matching binaries and configuration. Old Messaging binaries refuse the upgraded schema. A restore loses writes made since the backup.

## Switch compatible binaries

Use `upgrade.py` only for binary changes on an existing media-enabled stack with compatible database schemas in **both** directions. Pause clients during the switch. Back up PostgreSQL and instance state, including object storage, together. Verify the binary source. Leave both release directories intact.

Use the same exported settings and local Docker Engine as for startup. The helper accepts the base Compose file or `compose.yaml:verify.yaml`. Unset Docker host and context overrides, orphan removal and any custom Messaging URL. Do not mix the helper with Ansible reconciliation, a split deployment or other simultaneous changes.

```sh
previous="$EW_BIN"
next="$(cd .. && pwd -P)/lab-bin-next"
EW_BIN="$next" ./build.sh &&
  python3 -B upgrade.py "$next" &&
  export EW_BIN="$next"
```

The build stages all three binaries together. The helper checks permissions, mounts and health, switches just the three servers using preloaded images and checks the gateway. After a successful switch, retain the new `EW_BIN` in future shells and [verify delivery](#verify).

A failed switch attempts to restore and verify the previous binaries. The command exits unsuccessfully even when recovery succeeds. The helper never reverses migrations or restores data.

- If recovery is unverified, inspect `docker compose ps -a` with the original settings. After confirming database and state compatibility, run `EW_BIN="$previous" docker compose up -d --no-deps --force-recreate --pull never --wait --wait-timeout 90 identity messaging core`. Check the gateway and set `EW_BIN` to the verified release.
- To revert a healthy deployment while the previous release is still compatible, run `python3 -B upgrade.py "$previous" && export EW_BIN="$previous"`.
- To test provisioning, build and rollback offline, run `python3 -B -m unittest -v test_media test_upgrade`.

## Move messaging

After [verification](#verify), simulate a separate deployment with a second Compose project on the disposable host. Keep the original database, object store and endpoint. Use a unique secondary project name.

```sh
export EW_PRIMARY="$COMPOSE_PROJECT_NAME"
docker compose stop messaging
docker compose -p "${EW_PRIMARY}-split" -f messaging.yaml up -d
"$EW_EXCHANGE" http://127.0.0.1:18080 http://127.0.0.1:18025
docker compose -p "${EW_PRIMARY}-split" -f messaging.yaml down
docker compose start messaging
```

Only one Messaging deployment should serve the alias during the drill. A second host needs private routing, authenticated connections to PostgreSQL and object storage, matching certificate names and a stable upstream URL. Keep public client settings unchanged.

See [local Ansible and offline WireGuard checks](ansible/README.md) for staging verification and idempotent local startup.

## Operations

Messaging accepts files from 1 to 2,000,000,000 bytes. By default each sender has 50,000,000,000 bytes across pending and completed uploads. Lower `EW_MEDIA_FILE_BYTES` or `EW_MEDIA_QUOTA_BYTES` before startup to suit the lab. These limits do not reserve disk space. Monitor both the database volume and `$EW_STATE/media/data`. See [Messaging](https://github.com/elsewire/server-messaging#file-transfers) for expiration and retry behavior.

Only the gateway should set the client IP header. Anyone able to reach Core directly could spoof that header. Never expose private networks or management ports. Database, object storage and test SMTP hops use local plaintext.

During a registration spike compare code issuance with failures, inspect mail relay health and reject excess traffic before it reaches the gateway. Keep responses generic. The in-memory per-IP limits reset each minute and on process restart. They do not coordinate across replicas. Keep users behind shared NAT in mind. Avoid collecting payloads, authentication material or email addresses as diagnostic labels.

Use `docker compose down` with the same project and overlay list to stop the stack. The database volume and media directory remain intact. Always back up and restore the PostgreSQL volume and the entire private state directory at the same recovery point. Never run volume cleanup on a shared or production instance.

## Contributing

For setup changes, include your host and Compose versions and the verification steps you ran in the pull request.

For vulnerabilities, use **Security → Report a vulnerability** on GitHub if available. Otherwise, request a private contact from the maintainers without disclosing details publicly.

## License

Code uses [AGPL-3.0-only](LICENSE). Documentation uses [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Elsewire branding is reserved.
