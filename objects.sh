#!/bin/sh
set -eu
# Keep the management endpoints on container loopback. Only S3 serves the
# private network shared with Messaging.
weed server -dir=/data -ip=127.0.0.1 -ip.bind=127.0.0.1 -volume.max=16 \
    -s3 -s3.ip.bind=0.0.0.0 -s3.config=/config/s3.json -filer &
server=$!
trap 'kill -TERM "$server" 2>/dev/null || true; wait "$server"' TERM INT
until wget -qO- http://127.0.0.1:8333/status >/dev/null 2>&1 &&
      wget -qO- http://127.0.0.1:8888/ >/dev/null 2>&1; do
    kill -0 "$server"
    sleep 1
done
# The shell can return success before the filer is ready. Verify the bucket.
bucket_exists() {
    wget -qO- http://127.0.0.1:8888/buckets/elsewire/ >/dev/null 2>&1
}
for attempt in 1 2 3 4 5; do
    bucket_exists && break
    echo 's3.bucket.create -name=elsewire' | timeout 6 weed shell -master=127.0.0.1:9333 || true
    sleep 1
done
if ! bucket_exists; then
    echo "Object storage initialization failed" >&2
    kill -TERM "$server" 2>/dev/null || true
    wait "$server" || true
    exit 1
fi
wait "$server"
