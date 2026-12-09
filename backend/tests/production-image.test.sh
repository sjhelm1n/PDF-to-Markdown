#!/bin/sh
set -eu

test_image="${1:?Usage: sh backend/tests/production-image.test.sh IMAGE}"
script_dir="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
test "$(uname -m)" = aarch64
test "$(docker image inspect -f '{{.Os}}/{{.Architecture}} {{.Config.User}}' "$test_image")" \
    = 'linux/arm64 10001:10001'

fixture_dir="$(mktemp -d /tmp/pdf2md-ocr-smoke.XXXXXXXX)"
run_id="${fixture_dir##*/}"
run_label="com.pdf2md.ocr-smoke=$run_id"
fixture="$fixture_dir/streamgage.pdf"

cleanup() {
    status=$?
    trap - 0
    trap '' HUP INT TERM
    failed=0
    containers="$(docker ps -aq --no-trunc --filter "label=$run_label")" || failed=1
    for container in $containers; do
        docker rm -f "$container" >/dev/null || failed=1
    done
    volumes="$(docker volume ls -q --filter "label=$run_label")" || failed=1
    for volume in $volumes; do
        docker volume rm "$volume" >/dev/null || failed=1
    done
    rm -f -- "$fixture" && rmdir -- "$fixture_dir" || failed=1
    if [ "$failed" -ne 0 ]; then
        echo "Smoke cleanup failed. Docker label: $run_label. Fixture directory: $fixture_dir" >&2
        exit 1
    fi
    exit "$status"
}
trap cleanup 0
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

curl -fsSL https://pubs.usgs.gov/fs/2011/3001/pdf/fs2011-3001.pdf -o "$fixture"
printf '%s  %s\n' 0360be009eb441bd415c46a5c5d99c647fadfac9d04e9d4191952f5feeb91584 "$fixture" |
    sha256sum -c -
chmod 0644 "$fixture"
test_volume="$(docker volume create --label "$run_label" "$run_id-cache")"

run_smoke() {
    phase="$1"
    shift
    docker run --rm -i --name "$run_id-$phase" --label "$run_label" \
        --pull never --cpus 4 --memory 16g \
        -e DOCLING_DEVICE=cpu -e DOCLING_NUM_THREADS=4 -e PDF2MD_ENGINES=docling \
        -e HF_HUB_DISABLE_TELEMETRY=1 "$@" \
        --mount "type=volume,src=$test_volume,dst=/home/pdf2md/.cache" \
        --mount "type=bind,src=$fixture,dst=/tmp/streamgage.pdf,readonly" \
        "$test_image" python - /tmp/streamgage.pdf < "$script_dir/smoke_docling_cpu.py"
}

run_smoke provision -e HF_HUB_OFFLINE=0
run_smoke cached --network none -e HF_HUB_OFFLINE=1
