# Operate a local Elsewire lab

This playbook checks an existing staged release on the controller. Startup is opt-in. It uses the local Docker Engine socket at `/var/run/docker.sock` and the base Compose file. It never builds images, initializes credentials, contacts an SSH host or configures networking. The optional WireGuard review is offline.

## Check the stage

Follow the [standalone setup](../README.md) through initialization and build on an authorized disposable host. Use an ordinary account with a dedicated project name starting with `elsewire-`. Select an unused project for a new lab. Keep `EW_UID`, `EW_GID`, `EW_INSTANCE`, `EW_STATE`, `EW_BIN`, `COMPOSE_PROJECT_NAME` and any loopback port settings exported. Use canonical absolute paths and owner-only state directories. Unset Compose overlays, orphan removal, Docker host and context overrides and any `EW_MESSAGING_URL` override.

Use Python 3.13 or newer with ansible-core 2.22.1 and Docker Compose. No external Ansible collections are required. Run from the standalone directory.

```sh
ansible-playbook -i localhost, ansible/local.yaml --syntax-check
ansible-playbook -i localhost, ansible/local.yaml --check
```

The check validates local ownership, permissions and required files, including private media storage. It hashes the staged binaries, Caddyfile and `objects.sh`, then validates Compose interpolation. It does not read key or password contents. It does not verify certificate lifetimes, database or bucket contents, image availability or live health.

## Start only an authorized local project

Preload the pinned images from the base Compose file. Confirm that the selected project, existing containers and database volume belong to this lab. Access to the Docker socket is privileged. Never run this playbook with untrusted inventory, variables, binaries or Compose files.

```sh
ansible-playbook -i localhost, ansible/local.yaml --check -e "ew_start=$COMPOSE_PROJECT_NAME"
ansible-playbook -i localhost, ansible/local.yaml -e "ew_start=$COMPOSE_PROJECT_NAME"
```

The second command can start or recreate containers. Omitting `ew_start` always selects review mode. A mismatched project fails before execution. Compose reconciles existing containers and waits up to 90 seconds. Artifact labels trigger recreation when a binary or Caddyfile changes at the same path. An unchanged deployment should reuse its containers. Continue with the application checks in the standalone guide. Startup alone cannot demonstrate successful registration or delivery.

Use this same playbook for subsequent reconciliations. Plain Compose runs omit the revision labels and can recreate containers. Keep matching binaries, state, object storage and database together. Handle certificate rotation separately. Before starting 0.4.0 on an existing lab, review the [migration from 0.3.0](../README.md#upgrade-from-030) or the [earlier upgrade guides](../README.md#earlier-versions).

## Review a potential host split

The supported review models Core and PostgreSQL on the first host and Messaging on the second. Start from [the redacted example](wireguard.example.json) and supply current observations from authorized operators in a private file outside this tree. The example deliberately fails the freshness check. Never include a private key, preshared key, connection string, raw interface dump or credentials.

For each host record its tunnel IP, the SHA-256 fingerprints of its own and its peer's decoded WireGuard public keys as lowercase hex, the peer's exact allowed IPs, the WireGuard interface and the observed route interface for the opposite address. Provide the actual latest handshake time in Unix seconds. For both TLS destinations record the expected hostname, resolved tunnel IP and certificate DNS names. Confirm client certificate enforcement for Messaging and full hostname verification for PostgreSQL.

```sh
ansible-playbook -i localhost, ansible/local.yaml --check -e "ew_wireguard=/absolute/private/observations.json"
(cd ansible && python3 -B -m unittest -v test_wireguard)
```

The review requires reciprocal fingerprints, distinct private addresses, exact host routes, matching interfaces, handshakes within 180 seconds, matching service addresses, exact DNS names and the stated TLS controls. Combining this check with startup is rejected. A passing result means the observations agree. It cannot verify their provenance, current connectivity, firewall policy, certificate chains or live delivery.

A real split needs a separate reviewed deployment with private routing, server certificates for the selected names, authenticated database TLS and access limited to required peers. Existing Compose aliases, development certificates and local plaintext database settings are insufficient. Retain the public client endpoint, run the two-account exchange again and confirm that reconnect and retry behavior remain intact.
