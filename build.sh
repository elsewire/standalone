#!/bin/sh
set -eu
umask 022
cd "$(dirname "$0")"
: "${EW_BIN:?Set EW_BIN to a new or empty directory}"
# Stage next to the destination so one rename publishes the complete set.
# Never replace a live release, even if a concurrent build finishes first.
if [ -L "$EW_BIN" ] || { [ -e "$EW_BIN" ] && ! [ -d "$EW_BIN" ]; } ||
   [ -n "$(find "$EW_BIN" -mindepth 1 -maxdepth 1 -print -quit 2>/dev/null)" ]; then
    echo "Use a fresh EW_BIN for each release" >&2
    exit 1
fi
parent=$(dirname -- "$EW_BIN")
mkdir -p -- "$parent"
stage=$(mktemp -d -- "$parent/.elsewire-build.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
trap 'exit 1' HUP INT TERM
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$PWD/target}"
# Keep compiler source locations useful without embedding operator paths.
export RUSTFLAGS="${RUSTFLAGS:-} --remap-path-prefix=$CARGO_TARGET_DIR=/build --remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/cargo --remap-path-prefix=$(cd .. && pwd -P)=/src"
for service in server-identity server-messaging server-core; do
    cargo build --locked --release --manifest-path "../$service/Cargo.toml"
    install -m 755 "$CARGO_TARGET_DIR/release/$service" "$stage/$service"
done
mv -T --no-copy -- "$stage" "$EW_BIN"
