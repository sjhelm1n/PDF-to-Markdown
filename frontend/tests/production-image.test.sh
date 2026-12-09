#!/bin/sh
set -eu

test_image="${1:?Usage: sh frontend/tests/production-image.test.sh IMAGE}"
test_container="$(docker run --detach --network none --pull never "$test_image")"

cleanup() {
    docker rm -f "$test_container" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

attempt=0
until docker exec "$test_container" \
    wget -q -O /dev/null http://127.0.0.1:8080/; do
    attempt=$((attempt + 1))
    if [ "$attempt" -ge 20 ]; then
        docker logs "$test_container" >&2
        echo "Frontend container did not become ready." >&2
        exit 1
    fi
    sleep 1
done

worker_path="$(
    docker exec "$test_container" sh -c '
        set -- /usr/share/nginx/html/assets/pdf.worker.min-*.mjs
        [ "$#" -eq 1 ] && [ -f "$1" ] && printf "/assets/%s\n" "${1##*/}"
    '
)" || {
    echo "Expected exactly one bundled PDF.js worker." >&2
    exit 1
}

if ! response_headers="$(
    docker exec "$test_container" wget -S --spider \
        "http://127.0.0.1:8080${worker_path}" 2>&1
)"; then
    printf '%s\n' "$response_headers" >&2
    exit 1
fi
printf 'Testing %s\n' "$worker_path"
printf '%s\n' "$response_headers"

if ! printf '%s\n' "$response_headers" |
    grep -Eq '^[[:space:]]*HTTP/[0-9.]+[[:space:]]+200([[:space:]]|$)'; then
    echo "Expected an HTTP 200 response for the PDF.js worker." >&2
    exit 1
fi

if ! printf '%s\n' "$response_headers" |
    grep -Eiq '^[[:space:]]*Content-Type:[[:space:]]*application/javascript([[:space:]]*;.*)?[[:space:]]*$'; then
    echo "Expected the PDF.js worker to be served as application/javascript." >&2
    exit 1
fi
