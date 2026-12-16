#!/bin/sh
# Generate a new instance once. Never replace database credentials in place.
set -eu
umask 077
script_dir=$(cd "$(dirname "$0")" && pwd -P)
: "${EW_STATE:?set EW_STATE to a new absolute directory}"
case "$EW_STATE" in /*) ;; *) echo "Use an absolute EW_STATE" >&2; exit 1;; esac
mkdir -m 700 "$EW_STATE"
cd "$EW_STATE"
mkdir keys core identity messaging
for ca in server client; do
  openssl req -new -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 365 \
    -subj "/CN=Elsewire $ca development CA" -addext "basicConstraints=critical,CA:TRUE" \
    -keyout "keys/$ca.key" -out "keys/$ca.pem"
done
for service in identity messaging core; do
  ca=server
  peer=client
  usage=serverAuth
  if [ "$service" = core ]; then
    ca=client
    peer=server
    usage=clientAuth
  fi
  openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
    -subj "/CN=$service" -keyout "$service/key.pem" -out "keys/$service.csr"
  printf 'basicConstraints=critical,CA:FALSE\nsubjectAltName=DNS:%s\nextendedKeyUsage=%s\n' "$service" "$usage" > "keys/$service.ext"
  openssl x509 -req -in "keys/$service.csr" -CA "keys/$ca.pem" -CAkey "keys/$ca.key" \
    -CAcreateserial -days 90 -extfile "keys/$service.ext" -out "$service/cert.pem"
  cp "keys/$peer.pem" "$service/ca.pem"
done
openssl rand -hex 32 > keys/postgres
for db in identity messaging; do
  password=$(openssl rand -hex 32)
  printf 'postgresql://%s:%s@db:5432/%s\n' "$db" "$password" "$db" > "$db/database"
  printf "CREATE ROLE %s LOGIN PASSWORD '%s';\nCREATE DATABASE %s OWNER %s;\nREVOKE CONNECT ON DATABASE %s FROM PUBLIC;\n" "$db" "$password" "$db" "$db" "$db" >> keys/init.sql
done
# Only these individual files are mounted into PostgreSQL with its own UID.
# Both ancestor directories remain mode 0700 on the host.
chmod 444 keys/init.sql keys/postgres
"$script_dir/init-media.sh"
"$script_dir/init-auth.sh"
