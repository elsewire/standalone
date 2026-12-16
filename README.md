# Elsewire Standalone

Self-host Awakening 0.1.0 on Linux with Docker Compose. Try email signup, look up a profile and exchange direct text between two devices.

**Use synthetic accounts on a private host.** This early release stores messages in plaintext on the instance. Mailpit exposes every message to anyone with local access. Keep the ports on loopback. A public deployment needs a trusted mail relay, public HTTPS, operator-reviewed abuse controls and a protected database.

## Start

The reference setup uses Ubuntu 26.04 x86_64, Docker Engine 29 with Compose 5, Git, curl, OpenSSL, Python 3.11+, Rust 1.100.1, a C compiler and `protoc` 3.21.12. Run as an ordinary user with access to the local Docker Engine.

Start in a new directory. Keep the six checkouts side by side. These instructions assume each crate is at version 0.1.0.

```sh
for repo in standalone protocol server-core server-identity server-messaging libelsewire; do
  git clone "https://github.com/elsewire/$repo.git" || break
done
cd standalone
```

Choose an unused project name starting with `elsewire-` and fresh state and binary paths. Keep these settings in the same shell for the steps below.

```sh
export COMPOSE_PROJECT_NAME=elsewire-lab
export EW_UID="$(id -u)" EW_GID="$(id -g)"
lab_root=$(cd .. && pwd -P)
export EW_STATE="$lab_root/lab-state" EW_BIN="$lab_root/lab-bin-v1"
export EW_INSTANCE=elsewire.test
./init.sh
./build.sh
docker compose config -q
docker compose up -d --wait
curl --fail http://127.0.0.1:18080/healthz
```

Initialization refuses to overwrite a state directory. Keep it private and out of version control. The CA keys stay there. Core presents a separate client certificate to the two service endpoints. Treat certificates as development credentials and recreate a disposable environment before the 90-day leaves expire. PostgreSQL uses a project volume and two databases with separate logins. Its bootstrap script runs only on an empty volume. Reuse the same configuration, instance identity and database together on restart.

Compose waits for PostgreSQL, both private services and their databases, Core, and the gateway. Probes run once per second during startup and every 30 seconds in steady state. The gateway health endpoint checks Core liveness. Use the [exchange test](#verify) to verify the downstream services. For startup failures, check `docker compose ps -a` and confirm that ports 18080 and 18025 are free before retrying. Only the gateway should set the client IP header. Anyone able to reach Core directly could spoof that header. Never expose private networks or management ports. Database and test SMTP hops are local plaintext.

## Connect two devices

For each Android emulator or dedicated USB debug device, replace `SERIAL` with its ID from `adb devices`.

```sh
adb -s SERIAL reverse tcp:18080 tcp:18080
```

Enter `http://127.0.0.1:18080` in the client. Register two different test accounts with disposable passwords. Retrieve each code from [Mailpit](http://127.0.0.1:18025) on the host. Find the other account by its exact username and send a message. After testing, remove each mapping with `adb -s SERIAL reverse --remove tcp:18080`.

## Verify

On a disposable instance, enable the test overlay to give the gateway container access to internal health endpoints. Build the client harness in a separate target directory.

```sh
export COMPOSE_FILE=compose.yaml:verify.yaml
docker compose up -d --wait
cargo build --manifest-path ../libelsewire/Cargo.toml --locked --bin exchange --target-dir "$PWD/target"
export EW_EXCHANGE="$PWD/target/debug/exchange"
python3 verify.py
```

The test enrolls three new synthetic accounts, discards a successful response, retries, checks isolation, restarts messaging and checks offline recovery. It inspects captured logs and counters for synthetic data. Allow at least 60 seconds between bursts. On an idle stack after a fresh rate window, run `python3 limits.py` once. The ninth email challenge must fail. Review the [monitoring setup](monitoring/README.md) for dashboard and notification tests.

## Upgrade a running lab

Use this procedure for a binary-only change with compatible database schemas in **both** directions. Pause clients during the switch. Keep a coordinated recovery point for PostgreSQL and instance state. Confirm the trusted source or verify the supplied release checksums before running any binaries. Leave both release directories intact.

Use the same exported settings and local Docker Engine as for startup. The helper accepts the base Compose file or `compose.yaml:verify.yaml`. Unset Docker host and context overrides, orphan removal and any custom Messaging URL. Do not mix the helper with Ansible reconciliation, a split deployment or other simultaneous changes. When adopting these health checks on an older lab, first run `docker compose up -d --wait` with the current release.

```sh
previous="$EW_BIN"
next="$lab_root/lab-bin-v2"
EW_BIN="$next" ./build.sh &&
  python3 -B upgrade.py "$next" &&
  export EW_BIN="$next"
```

The build publishes all three binaries together by renaming a sibling directory. A failed build leaves the original set untouched. The upgrade checks local permissions, current mounts and health, reconciles just the three servers with preloaded images and checks the gateway. Database, mail and gateway containers stay in place. Keep the new `EW_BIN` setting in future shells after a successful switch.

A failed switch attempts to restore and verify the previous binaries. The command exits unsuccessfully even when recovery succeeds. If recovery is unverified or the host lost power, inspect `docker compose ps -a` with the original settings. Once the database and state are confirmed compatible, recover explicitly with `EW_BIN="$previous" docker compose up -d --no-deps --force-recreate --pull never --wait --wait-timeout 90 identity messaging core`. Check the gateway and set `EW_BIN` to the verified release. The helper never reverses migrations or restores data.

After a healthy switch, exercise registration and delivery on a disposable lab using the [verification steps](#verify). To revert a healthy deployment while the previous release is still compatible, run `python3 -B upgrade.py "$previous" && export EW_BIN="$previous"`. Run the offline build and rollback tests with `python3 -B -m unittest -v test_upgrade`.

## Move messaging

On the disposable host, simulate a separate deployment with a second Compose project. Keep the original database and endpoint. Use a unique secondary project name.

```sh
export EW_PRIMARY="$COMPOSE_PROJECT_NAME"
docker compose stop messaging
docker compose -p "${EW_PRIMARY}-split" -f messaging.yaml up -d
"$EW_EXCHANGE" http://127.0.0.1:18080 http://127.0.0.1:18025
docker compose -p "${EW_PRIMARY}-split" -f messaging.yaml down
docker compose start messaging
```

Only one messaging deployment should serve the alias during the drill. A real second host needs private routing, authenticated database encryption, matching certificate names and a stable upstream URL. Keep public client settings unchanged.

See [local Ansible and offline WireGuard checks](ansible/README.md) for staging verification and idempotent local startup.

## Operations

During a registration spike compare code issuance with failures, inspect mail relay health and reject excess traffic before it reaches the gateway. Keep responses generic. The in-memory per-IP limits reset each minute and on process restart. They do not coordinate across replicas. Keep users behind shared NAT in mind. Avoid collecting payloads, authentication material or email addresses as diagnostic labels.

Use `docker compose down` with the same project and overlay list to stop the stack. The database remains intact. Restore databases and identity material only from a coordinated recovery point. Never run volume cleanup on a shared or production instance.

## Contributing

For setup changes, include your host and Compose versions and the verification steps you ran in the pull request.

For vulnerabilities, use **Security → Report a vulnerability** on GitHub if available. Otherwise, request a private contact from the maintainers without disclosing details publicly.

## License

Code uses [AGPL-3.0-only](LICENSE). Documentation uses [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Elsewire branding is reserved.
