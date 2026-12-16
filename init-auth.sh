#!/bin/sh
# Provision a single data-encryption key per Identity database.
set -eu
umask 077
: "${EW_STATE:?set EW_STATE to the existing state directory}"
case "$EW_STATE" in /*) ;; *) echo "Use an absolute EW_STATE" >&2; exit 1;; esac
test ! -L "$EW_STATE/identity" && test -f "$EW_STATE/identity/database" || {
    echo "Expected an initialized Identity directory" >&2
    exit 1
}
cd "$EW_STATE/identity"
stage=$(mktemp .totp.XXXXXXXX)
trap 'rm -f -- "$stage"' EXIT
openssl rand -hex 32 > "$stage"
# A hard link publishes the complete file without replacing an existing key,
# including one created concurrently by another administrator.
ln -T -- "$stage" totp.key || {
    echo "Could not install totp.key. Preserve the existing key with the database." >&2
    exit 1
}
