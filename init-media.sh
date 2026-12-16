#!/bin/sh
# Add private object storage to a new instance or an existing 0.1.0 lab.
set -eu
umask 077
: "${EW_STATE:?set EW_STATE to the existing state directory}"
case "$EW_STATE" in /*) ;; *) echo "Use an absolute EW_STATE" >&2; exit 1;; esac
cd "$EW_STATE"
test -f messaging/database || { echo "Initialize the instance first" >&2; exit 1; }
if [ -e media ] || [ -L media ]; then
    echo "Refusing to replace existing media storage" >&2
    exit 1
fi
stage=$(mktemp -d .media.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
mkdir "$stage/client" "$stage/data"
access=$(openssl rand -hex 10)
secret=$(openssl rand -hex 32)
printf '%s\n' "$access" > "$stage/client/access"
printf '%s\n' "$secret" > "$stage/client/secret"
printf '{"identities":[{"name":"messaging","credentials":[{"accessKey":"%s","secretKey":"%s"}],"actions":["Read:elsewire","Write:elsewire"]}]}\n' "$access" "$secret" > "$stage/s3.json"
mv -T -- "$stage" media
