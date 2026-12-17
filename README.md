# Elsewire Standalone

Run a private Elsewire instance on Linux with Docker Compose. Exchange direct text, test a bot or try files, groups and channels on Android. The stack includes a private S3-compatible store and a local test mailbox.

**0.9.0 improves recovery from stalled requests and interrupted sends.** Use v0.9.0 for Standalone, all three servers and Desktop. Android, protocol and libelsewire stay at v0.7.0. [Upgrading from 0.8.0](#upgrade-to-090) keeps both database schemas.

**Use synthetic accounts and files on a private host.** The operator can read cloud messages, files, groups and channels. Anyone with local access to Mailpit can read verification codes. Keep the ports on loopback. This source preview includes no public binaries.

[Build for desktop](https://github.com/elsewire/desktop/tree/v0.9.0) · [Build for Android](https://github.com/elsewire/android/tree/v0.7.0) · [Release notes](https://github.com/elsewire/standalone/releases/tag/v0.9.0) · [Component revisions](https://github.com/elsewire/standalone/releases/download/v0.9.0/components.json)

## Start

The reference setup uses Ubuntu 26.04 x86_64, Docker Engine 29 with Compose 5, Git, curl, OpenSSL, Python 3.11+, Rust 1.100.1, a C compiler and `protoc` 3.21.12. Run as an ordinary user with access to the local Docker Engine.

Start in a new directory. Keep the six checkouts side by side. Stop if any command fails.

```sh
for repo in standalone server-core server-identity server-messaging; do
  git clone --branch v0.9.0 "https://github.com/elsewire/$repo.git" || break
done
for repo in protocol libelsewire; do
  git clone --branch v0.7.0 "https://github.com/elsewire/$repo.git" || break
done
cd standalone
```

Choose an unused project name starting with `elsewire-` and fresh state and binary paths. Keep these settings in the same shell for the steps below.

```sh
export COMPOSE_PROJECT_NAME=elsewire-lab
export EW_UID="$(id -u)" EW_GID="$(id -g)"
lab_root=$(cd .. && pwd -P)
export EW_STATE="$lab_root/lab-state" EW_BIN="$lab_root/lab-bin-0.9.0"
export EW_INSTANCE=elsewire.test
./init.sh
./build.sh
docker compose config -q
docker compose up -d --wait
curl --fail http://127.0.0.1:18080/healthz
```

`init.sh` creates a new private state directory and runs both `init-media.sh` and `init-auth.sh`. Keep this directory out of version control. It contains the development CA keys, service credentials, TOTP encryption key and SeaweedFS data. Core presents a client certificate to the two private services. Recreate disposable labs before the 90-day service certificates expire.

PostgreSQL uses a project volume and two databases with separate logins. Bootstrap runs only on an empty volume. The `objects` service creates the private `elsewire` bucket. Only Messaging shares its internal network. Keep the same project, state directory, instance name and volume on restart.

The gateway health endpoint checks Core liveness. Use the [exchange test](#verify) to verify downstream services. For startup failures, check `docker compose ps -a`, confirm that ports 18080 and 18025 are free and check that `objects` can write to `$EW_STATE/media/data`.

## Authentication

Set `EW_PUBLIC_ORIGIN` to the exact origin clients use, without a path or trailing slash. Compose defaults to `http://127.0.0.1:$EW_PORT` with port `18080` if unset. Use the same address on every device. Key files are bound to the origin and instance, so switching from an IP address to a hostname can prevent sign-in.

Keep `$EW_STATE/identity/totp.key` private. Identity reads it through `EW_TOTP_KEY_FILE` at `/config/totp.key`. Provisioning installs 32 random bytes as 64 lowercase hex characters and one newline, atomically and without overwriting an existing file. **Restore the original key with the database and use it on every Identity replica.** A replacement cannot decrypt existing authenticator secrets.

### Passkeys

Leave both passkey variables empty in the loopback lab. An HTTPS deployment needs all three steps below.

- Set `EW_PASSKEY_RP_ID` to the exact DNS hostname in `EW_PUBLIC_ORIGIN`, without a scheme or port.
- Set `EW_ANDROID_ORIGIN` to `android:apk-key-hash:` followed by the unpadded base64url SHA-256 digest of the installed app's signing certificate.
- Serve Digital Asset Links at `/.well-known/assetlinks.json` on that host. Associate the installed package and signing certificate with `delegate_permission/common.get_login_creds`. Use a compatible Credential Manager provider on Android 9 or later.

A virtual authenticator test checks registration and signature verification with simulated credential selection. Discovery and sign-in with a real Android provider remain unverified.

## Connect a desktop client

[Build Desktop](https://github.com/elsewire/desktop/tree/v0.9.0#build-and-run) alongside the existing protocol and libelsewire checkouts. The full graphical application is still under test. Open the local vault with a separate passphrase of at least 10 characters.

For the default lab, enter `http://127.0.0.1:18080`. Choose **Create an account**, select **Send email code** and retrieve the code from [Mailpit](http://127.0.0.1:18025) on the host. To sign in again, enter the instance `elsewire.test`, email, password and an authenticator code if prompted. Type the exact `@username` in Search and press Enter. Exchange a message in each direction.

Loopback refers to the machine running the client. For a VM or another computer, forward the gateway over a private tunnel to the same loopback port or configure HTTPS for all clients. Keep the mailbox on the server host.

## Connect two devices

For each Android emulator or dedicated USB debug device, replace `SERIAL` with its ID from `adb devices`.

```sh
adb -s SERIAL reverse tcp:18080 tcp:18080
```

1. Enter `http://127.0.0.1:18080` in the [Android client](https://github.com/elsewire/android/tree/v0.7.0). Register two test accounts with disposable passwords. Retrieve each code from [Mailpit](http://127.0.0.1:18025) on the host.
2. Find the other account by its exact username. Send a message, then tap the paperclip and choose a nonempty file. Media travels as a document without an inline preview.
3. Bring the other app to the foreground. Tap the attachment to save a copy. To check a new session, sign in to either account on another device and save the same file.
4. After testing, remove each mapping with `adb -s SERIAL reverse --remove tcp:18080`.

## Bot API

[Run the bot check](BOTS.md#try-a-round-trip) on a disposable lab to create a bot, send it cloud text and verify its reply. The gateway routes JSON requests at `POST /bot/{method}` alongside the existing Protobuf client API at `POST /v1`. A bot can reply only after receiving direct text from that local account. The bot operator can read messages sent to it.

## Secret Chats

Use two different accounts on the same origin. On both devices, open Secret Chats, find the exact username and exchange public cards in person or through an independently authenticated channel. Check the entire card and account ID before pairing. Follow the [Android](https://github.com/elsewire/android/tree/v0.7.0#secret-chats) or [Desktop](https://github.com/elsewire/desktop/tree/v0.9.0#secret-chats) instructions for the exact controls.

Cloud is the default. Changing the preference affects new direct conversations only. Open Secret Chats explicitly to see the separate encrypted history. Keys and history stay in each device's encrypted snapshot for one login, up to 30 days. Logout, expiry, replacement or loss of the device ends access. Restoring an account cannot recover this history.

The operator sees account and mailbox IDs, request IDs, timing and sizes. An accepted envelope may target an inactive mailbox. Envelopes persist in PostgreSQL and backups with no automatic expiry or per-account quota. Monitor database growth. This preview has no external security audit, forward secrecy, rollback protection or secure erasure guarantee.

## Voice calls

Keep the same paired Secret Chat open on both devices. On Desktop, choose **Listen for calls** before dialing or answering and keep the window in focus. Choose **Call** on one device and **Answer** on the other. To decline, use **Decline** on Android or **End call and stop listening** on Desktop. Allow microphone access and use headphones. Calls are one-to-one, foreground only and limited to 30 minutes. **Mute** releases input and sends silence while playback continues.

- **Relay** is the default. One [Core process](https://github.com/elsewire/server-core/tree/v0.9.0#voice-relay) must handle both ends over `POST /v1`. Its in-memory queue holds encrypted packets briefly. The operator sees mailboxes, timing and sizes. Calls leave no Messaging history.
- **Direct** requires both sides to opt in before calling. Choose **Add voice contact** on [Android](https://github.com/elsewire/android/tree/v0.7.0#voice-calls) or **Allow direct calls** before listening on [Desktop](https://github.com/elsewire/desktop/tree/v0.9.0#voice-calls). Each peer then learns the other’s local IP and port. With HTTPS, direct UDP requires reachable private IPv4 addresses with matching first three octets and a TTL of one. HTTP labs use loopback. Separate emulators using `adb reverse` should expect relay.

Audio switches to direct only after authenticated probes and returns to relay on loss of proof. Core still checks sessions through Identity. Loss of peer or server contact for 12 seconds ends the call. Slow relays can interrupt the 8 kHz mono stream. There is no Internet NAT traversal or independent security audit.

## Verify

On a disposable instance, enable the test overlay to give the gateway container access to internal health endpoints. Build the client harness in a separate target directory.

```sh
export COMPOSE_FILE=compose.yaml:verify.yaml
docker compose up -d --wait
cargo build --manifest-path ../libelsewire/Cargo.toml --locked --bin exchange --target-dir "$PWD/target"
export EW_EXCHANGE="$PWD/target/debug/exchange"
python3 -B verify.py --community
```

The exchange test enrolls three synthetic accounts and retries a message and a two-chunk upload after lost acknowledgements. It restarts Messaging, downloads matching bytes through new sender and recipient sessions and checks that the third account gets `not_found`. It also checks offline recovery and scans captured logs and counters for test data.

With `--community`, three more accounts test group and channel posting, moderation, retries and loss of access across sessions. Omit the flag for the direct exchange alone. To try the same roles manually, open [Groups and Channels](https://github.com/elsewire/android/tree/v0.7.0#groups-and-channels) in Chats.

Run the [three-session check](https://github.com/elsewire/libelsewire/blob/v0.7.0/src/bin/exchange/secret.rs) on the same lab. It tests encrypted text both ways, retries after a lost acknowledgement and attempts to poll the paired mailbox using a second login of the same account. That login should receive only the cloud message. Allow a minute for the registration budget to reset if you have already created other test accounts.

```sh
"$EW_EXCHANGE" "http://127.0.0.1:${EW_PORT:-18080}" "http://127.0.0.1:${EW_MAIL_PORT:-18025}" --secret-chats
```

Run the [voice check](https://github.com/elsewire/libelsewire/blob/v0.7.0/src/bin/exchange/voice.rs) separately. It creates two accounts and exchanges synthetic audio in both directions for every combination of contact choices. Only mutual consent should produce direct loopback traffic. This tests routing without microphones or speakers.

```sh
"$EW_EXCHANGE" "http://127.0.0.1:${EW_PORT:-18080}" "http://127.0.0.1:${EW_MAIL_PORT:-18025}" --voice
```

- To test quota enforcement, export `EW_MEDIA_QUOTA_BYTES=300000` **before** starting a fresh lab. Run `python3 verify.py --check-quota` in place of the last command. A second upload exceeds the quota by one byte.
- To test throttling, wait at least 60 seconds without traffic and run `python3 limits.py` once. The ninth email challenge must fail.
- For dashboard and notification tests, see the [monitoring setup](monitoring/README.md).

To check authentication independently, run this against the default disposable loopback lab. The harness registers a key account, signs in from a second device, enrolls an authenticator, checks replay rejection and waits for a fresh code.

```sh
cargo run --manifest-path ../libelsewire/Cargo.toml --locked --bin auth --target-dir "$PWD/target" -- http://127.0.0.1:18080
```

## Upgrade to 0.9.0

From **0.8.0**, keep Identity schema 3 and Messaging schema 5. The compatible switch below preserves the instance, sessions and bot offsets. **For older stacks**, first complete the [0.8.0 schema migration](https://github.com/elsewire/standalone/tree/v0.8.0#upgrade-to-080) and its prerequisites. For 0.5.0 or earlier, see [Upgrade to 0.6.0](#upgrade-to-060). From 0.6.0 follow the [0.7.0 upgrade](https://github.com/elsewire/standalone/tree/v0.7.0#upgrade-to-070) first.

1. Pause clients, bots and other writers. Verify a consistent backup of both databases, the entire `EW_STATE` directory (including object storage and the TOTP key) and instance configuration. Keep the 0.8.0 checkout and binaries. Start the original stack again if necessary and check its health before switching.
2. In a new directory, run **only the clone block** under [Start](#start). Skip initialization. Keep the existing Compose project, volume, absolute `EW_STATE` and current `EW_BIN`, user IDs, ports and authentication settings.
3. Check that the release sources match the [component manifest](https://github.com/elsewire/standalone/releases/download/v0.9.0/components.json). Leave both release directories intact.

### Switch compatible binaries

Run these commands from the new Standalone checkout **without** `--migrate`. This mode requires schemas compatible in both directions. The migration mode for schema changes checks all server mounts before reopening the gateway and has no automatic rollback.

Use the same exported settings and local Docker Engine as for startup. The helper accepts the base Compose file or `compose.yaml:verify.yaml`. Unset Docker host and context overrides, orphan removal and any custom Messaging URL. Do not mix the helper with Ansible reconciliation, a split deployment or other simultaneous changes.

```sh
previous="$EW_BIN"
next="$(cd .. && pwd -P)/lab-bin-0.9.0"
EW_BIN="$next" ./build.sh &&
  python3 -B upgrade.py "$next" &&
  export EW_BIN="$next"
```

The build stages all three binaries together. The helper checks permissions, mounts and health, switches just the three servers using preloaded images and checks the gateway. Keep the new `EW_BIN` in future shells. **Only after a successful switch**, recreate the gateway from the same checkout to apply the [Caddy timeouts](Caddyfile).

```sh
docker compose up -d --no-deps --force-recreate --wait gateway &&
  curl --fail "http://127.0.0.1:${EW_PORT:-18080}/healthz"
```

The gateway step is separate from automatic server rollback. If it fails, keep clients paused, check `docker compose ps -a` and fix the gateway before retrying that step. Verify an existing login, cloud delivery and a bot poll before resuming traffic.

In the upgrade test, a bot read a message from Android before the switch and left it unconfirmed. After the switch the bot read it again and replied. The original Android session displayed the reply without another login.

### Recover from a failed switch

If the compatible server switch fails during activation, `upgrade.py` attempts to restore and verify the previous binaries. The command exits unsuccessfully even when recovery succeeds. The helper never reverses migrations or restores data.

- If recovery is unverified, inspect `docker compose ps -a` with the original settings. After confirming database and state compatibility, run `EW_BIN="$previous" docker compose up -d --no-deps --force-recreate --pull never --wait --wait-timeout 90 identity messaging core`. Check the gateway and set `EW_BIN` to the verified release.
- To revert a healthy deployment while the previous release is still compatible, run `python3 -B upgrade.py "$previous" && export EW_BIN="$previous"`.
- To test provisioning, build and rollback offline, run `python3 -B -m unittest -v test_auth test_media test_upgrade`.

## Upgrade to 0.6.0

From **0.4.0 or 0.5.0**, complete the [0.6.0 Secret Chat migration](https://github.com/elsewire/standalone/tree/v0.6.0#upgrade-to-060) first. Plan downtime for Messaging schema 3 to 4. Earlier binaries refuse schema 4. **Do not use `upgrade.py` across that boundary.** Restoring a pre-migration backup discards subsequent writes.

For earlier stacks, complete the applicable upgrades in order. Follow the [0.2.0 media migration](https://github.com/elsewire/standalone/tree/v0.2.0#upgrade-from-010), [0.3.0 authentication upgrade](https://github.com/elsewire/standalone/tree/v0.3.0#upgrade-from-020) and [0.4.0 room migration](https://github.com/elsewire/standalone/tree/v0.4.0#upgrade-from-030). Verify and back up each installation before the next step.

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

Caddy allows five seconds for headers, 15 seconds for request bodies, 30 seconds for writes and 60 seconds between requests on an idle connection. [Core](https://github.com/elsewire/server-core/tree/v0.9.0#operations) allows ten seconds for a Protobuf body and four for bot JSON. Check slow uplinks and proxy buffering when uploads time out.

Identity and Messaging select `READ COMMITTED` on their own PostgreSQL connections before migration. Host, database and role defaults remain unchanged.

Messaging accepts files from 1 to 2,000,000,000 bytes. By default each sender has 50,000,000,000 bytes across pending and completed uploads. Lower `EW_MEDIA_FILE_BYTES` or `EW_MEDIA_QUOTA_BYTES` before startup to suit the lab. These limits do not reserve disk space. Monitor both the database volume and `$EW_STATE/media/data`. See [Messaging](https://github.com/elsewire/server-messaging#file-transfers) for expiration and retry behavior.

Only the gateway should set the client IP header. Anyone able to reach Core directly could spoof that header. Never expose private networks or management ports. Database, object storage and test SMTP hops use local plaintext.

During a registration spike compare code issuance with failures, inspect mail relay health and reject excess traffic before it reaches the gateway. Keep responses generic. The in-memory per-IP limits reset each minute and on process restart. They do not coordinate across replicas. Keep users behind shared NAT in mind. Avoid collecting payloads, authentication material or email addresses as diagnostic labels.

Use `docker compose down` with the same project and overlay list to stop the stack. The database volume and media directory remain intact. Always back up and restore the PostgreSQL volume and the entire private state directory at the same recovery point. Never run volume cleanup on a shared or production instance.

## Contributing

For setup changes, include your host and Compose versions and the verification steps you ran in the pull request.

[Report vulnerabilities privately](https://github.com/elsewire/.github/security/advisories/new). Keep sensitive details out of public issues.

## License

Elsewire is a project by **Zero HQ**. Code uses [AGPL-3.0-only](LICENSE). Documentation uses [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Elsewire branding is reserved.
