# DGX Spark CPU deployment

This procedure deploys one Portainer stack named `pdf-to-markdown`. It runs two non-root containers on one Compose-managed bridge. Compose stores jobs and Docling models in two dedicated volumes. Only Nginx is published, on Spark loopback port 8085.

## 1. Publish the reviewed source

**MACBOOK TERMINAL.** From the repository root, review and test the changes. For a new Intel Mac environment, see the [Python 3.12 setup](local-validation.md#intel-mac-setup).

```bash
git status --short
git diff --check
git diff
npm --prefix frontend ci
(cd backend && .venv/bin/python -m unittest discover -s tests -v)
npm --prefix frontend run build
```

Review new files too. Stop on test or build failure. Commit and push the reviewed files to the Git remote when you approve them. From your published checkout, capture the exact revision and open the Spark session:

```bash
pdf2md_release="$(git rev-parse HEAD)" &&
printf 'Approved deployment commit: %s\n' "$pdf2md_release" &&
ssh -t ai_lab@spark-446e "PDF2MD_RELEASE=$pdf2md_release bash"
```

## 2. Check the host and clone

**DGX SPARK SSH TERMINAL.** Expect `aarch64`, working Docker and Compose, healthy existing services, and a free port 8085. Stop on a listener, a Docker port conflict, or an existing stack with the same name.

```bash
uname -m
docker version
docker compose version
docker ps --format '{{.Names}} {{.Status}} {{.Ports}}'
ss -ltn '( sport = :8085 )'
docker ps -a --filter label=com.docker.compose.project=pdf-to-markdown
docker network ls --filter name=pdf-to-markdown
docker volume ls --filter name=pdf-to-markdown
```

The `sudo install` command creates the app directory if absent. For an existing directory, confirm it is the intended pilot directory and owned by `ai_lab` before continuing.

```bash
if ! test -e /srv/docker/pdf-to-markdown; then
  sudo install -d -m 0750 -o ai_lab -g ai_lab /srv/docker/pdf-to-markdown
fi
stat -c '%U:%G %a %n' /srv/docker/pdf-to-markdown
cd /srv/docker/pdf-to-markdown
snapshot_existing() {
  docker inspect --format '{{.Name}} {{.Id}} {{.State.StartedAt}} {{.RestartCount}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}} {{json .NetworkSettings.Ports}} {{json .NetworkSettings.Networks}} {{json .Mounts}}' \
    openwebui ollama live-vlm-webui nginx portainer
}
snapshot_existing > existing-before.txt
cat existing-before.txt
```

Expect five running services. Keep the session open for the final comparison. If the clone already exists, inspect it and use the update instructions in step 7.

```bash
cd /srv/docker/pdf-to-markdown &&
git clone https://github.com/sjhelm1n/PDF-to-Markdown.git source &&
cd source &&
git switch --detach "$PDF2MD_RELEASE" &&
test "$(git rev-parse HEAD)" = "$PDF2MD_RELEASE" &&
git log -1 --oneline
```

## 3. Build the two native CPU release images

**DGX SPARK SSH TERMINAL.** From the approved source checkout:

```bash
cd /srv/docker/pdf-to-markdown/source &&
test "$(uname -m)" = aarch64 &&
test "$(git rev-parse HEAD)" = "$PDF2MD_RELEASE" &&
docker build --platform linux/arm64 -t "pdf-to-markdown-web:$PDF2MD_RELEASE" ./frontend &&
sh frontend/tests/production-image.test.sh "pdf-to-markdown-web:$PDF2MD_RELEASE" &&
docker build --platform linux/arm64 -t "pdf-to-markdown-api:$PDF2MD_RELEASE-cpu" ./backend &&
docker image inspect --format '{{.Os}}/{{.Architecture}} {{.Id}} user={{.Config.User}} {{json .RepoTags}}' \
  "pdf-to-markdown-web:$PDF2MD_RELEASE" "pdf-to-markdown-api:$PDF2MD_RELEASE-cpu"
```

Expect two `linux/arm64` images with the approved SHA in the tags. The production image check runs the built web image in a disposable container with no published port or external network. It discovers the hashed PDF.js worker and checks for `Content-Type: application/javascript` over HTTP. Stop if the check, either build, or the architecture check fails.

## 4. Deploy the Portainer stack

**DGX SPARK SSH TERMINAL.** Validate the complete stack YAML and display its contents:

```bash
cd /srv/docker/pdf-to-markdown/source &&
PDF2MD_HF_OFFLINE=0 docker compose -p pdf-to-markdown -f compose.yaml config --quiet &&
printf 'PDF2MD_RELEASE=%s\n' "$PDF2MD_RELEASE" &&
cat compose.yaml
```

**PORTAINER WEB INTERFACE.** Open your existing Portainer URL and select the Spark Docker Standalone environment. Go to **Stacks → Add stack → Web editor**, name it `pdf-to-markdown`, and paste the complete contents of [compose.yaml](../compose.yaml), starting at `name:`. Add these environment variables:

| Name | Value |
| --- | --- |
| `PDF2MD_RELEASE` | The full SHA printed above |
| `PDF2MD_HF_OFFLINE` | `0` for the first conversion |

Click **Deploy the stack**. Both services should become healthy. The stack should use only the two locally built images, the `pdf-to-markdown_default` bridge, and the `pdf-to-markdown_data` and `pdf-to-markdown_models` volumes. Stop if the API has a host port or either service attaches to another stack's network.

**DGX SPARK SSH TERMINAL.**

```bash
docker ps -a --filter label=com.docker.compose.project=pdf-to-markdown
docker network inspect --format '{{.Name}}' pdf-to-markdown_default
docker volume inspect --format '{{.Name}}' pdf-to-markdown_data pdf-to-markdown_models
```

Expect exactly two containers and only the web publication `127.0.0.1:8085->8080/tcp`.

## 5. Initialize models and verify cached conversion

**MACBOOK TERMINAL.** Open a second terminal and keep this tunnel running:

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8085:127.0.0.1:8085 ai_lab@spark-446e
```

In another Mac window, verify access and download the public fixture:

```bash
curl -fsSI http://127.0.0.1:8085/
curl -fsS http://127.0.0.1:8085/api/health
curl -fsS http://127.0.0.1:8085/api/engines
pdf2md_fixture_dir="$(mktemp -d)" &&
curl -fL https://pubs.usgs.gov/fs/2011/3001/pdf/fs2011-3001.pdf -o "$pdf2md_fixture_dir/streamgage.pdf" &&
open "$pdf2md_fixture_dir"
```

**WEB BROWSER.** Open [http://127.0.0.1:8085](http://127.0.0.1:8085), upload `streamgage.pdf`, select Docling, and convert. Model files download on the first conversion and persist in the model volume. If you plan to test scans, also convert a nonsensitive scanned fixture, such as a scanned public document or synthetic worksheet. Stop if either conversion fails.

**PORTAINER WEB INTERFACE.** Edit the same stack, set `PDF2MD_HF_OFFLINE=1`, and select **Update the stack**. This recreates the API with the existing volumes. Wait for health checks, then repeat the fixture conversions. Confirm Docling is still available, conversion completes, and the previously finished job can still be downloaded. Hugging Face offline mode tests reuse of cached models. The bridge still permits outbound traffic.

**WEB BROWSER.** Compare PDF and Markdown, including text, figures, source-page links and tables if present in your fixtures. Make an edit, preview it, save it, and download the ZIP. Verify `manual.md`, `metadata.json`, `image-index.json`, and the relative `images/` references in the extracted archive. The app exports the Markdown inside the ZIP. Unknown figure provenance may be `null`.

**DGX SPARK SSH TERMINAL.** Check the pilot resource use and confirm the existing services match the snapshot:

```bash
cd /srv/docker/pdf-to-markdown/source
pdf2md_api="$(docker compose -p pdf-to-markdown ps -q api)"
pdf2md_web="$(docker compose -p pdf-to-markdown ps -q web)"
test -n "$pdf2md_api" && test -n "$pdf2md_web" && docker stats --no-stream "$pdf2md_api" "$pdf2md_web"
cd /srv/docker/pdf-to-markdown
snapshot_existing > existing-after.txt
diff -u existing-before.txt existing-after.txt
```

Stop on an unexpected change to an existing service or if the pilot causes resource pressure.

## 6. Troubleshoot

**DGX SPARK SSH TERMINAL.** The published SSH session has `PDF2MD_RELEASE` set. Inspect the services with Compose using the same project name:

```bash
cd /srv/docker/pdf-to-markdown/source
docker compose -p pdf-to-markdown ps
docker compose -p pdf-to-markdown logs --tail 100 web api
docker compose -p pdf-to-markdown exec web wget -qO- http://api:8000/api/health
docker compose -p pdf-to-markdown exec api sh -c 'id; uname -m; python -m pip check; printenv HF_HUB_OFFLINE; du -sh /home/pdf2md/.cache /data'
```

If model initialization fails, inspect the API logs and retry the public fixture with `PDF2MD_HF_OFFLINE=0`. Repeat the cache verification once it succeeds. If the browser cannot connect, verify the tunnel and the loopback publication. If Nginx responds but the API does not, compare direct API access from the web container with the proxied health request.

## 7. Stop, update, or remove the application

**PORTAINER WEB INTERFACE.** Open **Stacks → pdf-to-markdown**. When there are no active jobs, use the stack's **Stop** and **Start** controls. To restart, stop and start the same stack and recheck health.

**DGX SPARK SSH TERMINAL.** For an update, pass the next approved SHA from the Mac as in step 1, fetch and check it out with the commands below, then repeat the native builds in step 3. Back in the same Portainer stack's **Editor**, paste the new complete Compose file, update `PDF2MD_RELEASE`, and deploy. Check health and a public fixture. A release that changes models may require the model initialization step again.

```bash
cd /srv/docker/pdf-to-markdown/source &&
git fetch origin &&
git switch --detach "$PDF2MD_RELEASE" &&
test "$(git rev-parse HEAD)" = "$PDF2MD_RELEASE"
```

### Frontend-only update

**DGX SPARK SSH TERMINAL.** After publishing the approved frontend fix, replace the placeholder with its full commit SHA and paste this block in Bash. It tests the ARM64 image before replacing `web`. The Compose override selects only the new web image and keeps the running web container's request-size limits.

```bash
(
  set -euo pipefail
  cd /srv/docker/pdf-to-markdown/source
  pdf2md_frontend_sha='<approved-frontend-commit-sha>'
  [[ "$pdf2md_frontend_sha" =~ ^[0-9a-f]{40}$ ]]
  test "$(uname -m)" = aarch64
  test -z "$(git status --porcelain)"

  service_id() {
    docker ps -q --filter label=com.docker.compose.project=pdf-to-markdown \
      --filter "label=com.docker.compose.service=$1"
  }
  pdf2md_api="$(service_id api)"
  pdf2md_web="$(service_id web)"
  pdf2md_api_started="$(docker inspect -f '{{.State.StartedAt}}' "$pdf2md_api")"
  pdf2md_api_image="$(docker inspect -f '{{.Config.Image}}' "$pdf2md_api")"
  [[ "$pdf2md_api_image" =~ ^pdf-to-markdown-api:([0-9a-f]{40})-cpu$ ]]
  export PDF2MD_RELEASE="${BASH_REMATCH[1]}"
  PDF2MD_MAX_UPLOAD_REQUEST_BYTES="$(docker exec "$pdf2md_web" printenv PDF2MD_MAX_UPLOAD_REQUEST_BYTES)"
  PDF2MD_MAX_EDIT_REQUEST_BYTES="$(docker exec "$pdf2md_web" printenv PDF2MD_MAX_EDIT_REQUEST_BYTES)"
  export PDF2MD_MAX_UPLOAD_REQUEST_BYTES PDF2MD_MAX_EDIT_REQUEST_BYTES

  git fetch origin
  git switch --detach "$pdf2md_frontend_sha"
  pdf2md_image="pdf-to-markdown-web:$pdf2md_frontend_sha"
  docker build --platform linux/arm64 -t "$pdf2md_image" ./frontend
  test "$(docker image inspect -f '{{.Os}}/{{.Architecture}}' "$pdf2md_image")" = linux/arm64
  sh frontend/tests/production-image.test.sh "$pdf2md_image"

  docker compose -p pdf-to-markdown -f compose.yaml -f - up -d \
    --no-deps --pull never --wait --wait-timeout 120 web <<EOF
services:
  web:
    image: $pdf2md_image
EOF

  test "$(service_id api)" = "$pdf2md_api"
  test "$(docker inspect -f '{{.State.StartedAt}}' "$pdf2md_api")" = "$pdf2md_api_started"
  pdf2md_web="$(service_id web)"
  test "$(docker inspect -f '{{.Config.Image}}' "$pdf2md_web")" = "$pdf2md_image"
  pdf2md_worker="$(docker exec "$pdf2md_web" sh -c '
    set -- /usr/share/nginx/html/assets/pdf.worker.min-*.mjs
    [ "$#" -eq 1 ] && [ -f "$1" ] && basename "$1"
  ')"
  pdf2md_headers="$(curl -fsSI "http://127.0.0.1:8085/assets/$pdf2md_worker")"
  printf '%s\n' "$pdf2md_headers"
  printf '%s\n' "$pdf2md_headers" | tr -d '\r' |
    grep -Ei '^Content-Type:[[:space:]]*application/javascript([[:space:]]*;.*)?$'
  curl -fsS http://127.0.0.1:8085/api/health
  curl -fsS http://127.0.0.1:8085/api/engines
)
```

Once the block passes, refresh the browser through the existing tunnel and open a public PDF to confirm the viewer renders it. The running stack has a new web image while Portainer retains its saved release. A subsequent Portainer stack update with that old release can restore the previous web image, so use the full-stack release procedure when you next intend to update both images.

### Backend-only update

On the Spark, RapidOCR attempted to download OCR weights into its Python package directory and received `PermissionError` as UID 10001. The backend image now sets `PDF2MD_RAPIDOCR_MODEL_DIR=/home/pdf2md/.cache/rapidocr`. With `DOCLING_DEVICE=cpu`, RapidOCR creates this directory on first use inside the existing model volume and caches its detection, classification and recognition weights and recognition dictionary there.

**MACBOOK TERMINAL.** From the repository root, review the patch and run the backend suite. Publish the approved patch only after approval to commit and push.

```bash
git status --short
git diff --check
git diff
(sed -n '1,240p' backend/tests/smoke_docling_cpu.py && sed -n '1,180p' backend/tests/production-image.test.sh)
(cd backend && .venv/bin/python -m unittest discover -s tests -v)
```

For the RapidOCR correction, after approval:

```bash
git add -- backend/Dockerfile backend/app/engines/docling.py \
  backend/tests/test_engines.py backend/tests/smoke_docling_cpu.py \
  backend/tests/production-image.test.sh docs/dgx-spark.md PROJECT.md
git diff --cached --check
git diff --cached
git commit -m "Store CPU RapidOCR models in the persistent cache" &&
  git push origin HEAD:main &&
  git rev-parse HEAD
```

**DGX SPARK SSH TERMINAL.** Replace the placeholder with the published commit SHA. Run the smoke test before opening the Portainer editor.

```bash
(
  set -euo pipefail
  cd /srv/docker/pdf-to-markdown/source
  pdf2md_sha='<approved-commit-sha>'
  [[ "$pdf2md_sha" =~ ^[0-9a-f]{40}$ ]]
  test "$(uname -m)" = aarch64
  test -z "$(git status --porcelain)"
  git fetch origin main
  git merge-base --is-ancestor "$pdf2md_sha" FETCH_HEAD
  git switch --detach "$pdf2md_sha"
  pdf2md_image="pdf-to-markdown-api:$pdf2md_sha-cpu"
  docker build --platform linux/arm64 -t "$pdf2md_image" ./backend
  sh backend/tests/production-image.test.sh "$pdf2md_image"
)
```

The smoke test runs a public USGS text PDF and a generated image-only scan through the image's FastAPI job flow and checks Markdown, ZIP integrity and the four OCR cache artifacts. It uses a disposable model volume and temporary job storage. A second container repeats both conversions with the same volume and `--network none`. Cleanup targets only Docker resources bearing this run's unique smoke label and its temporary fixture. Stop if either run or cleanup fails. For other backend releases, use the same smoke command with the candidate ARM64 CPU image tag.

**DGX SPARK SSH TERMINAL.** With the application idle, capture the current web and unrelated services in one shell session:

```bash
pdf2md_snapshot() {
  docker inspect -f '{{.Name}} {{.Id}} {{.State.StartedAt}} {{.State.Status}} {{.Config.Image}} {{json .NetworkSettings.Ports}}' \
    pdf-to-markdown-web-1 openwebui ollama live-vlm-webui nginx portainer
}
pdf2md_before="$(pdf2md_snapshot)"
printf '%s\n' "$pdf2md_before"
docker inspect -f '{{.Config.Image}} {{json .Mounts}}' pdf-to-markdown-api-1
docker exec pdf-to-markdown-api-1 printenv HF_HUB_OFFLINE
```

**PORTAINER WEB INTERFACE.** Open **Stacks → pdf-to-markdown → Editor**. The saved web image must resolve to the running `pdf-to-markdown-web:a0298a0920da6f09a5b8c7e00a52e61f46548fd0`. If the editor still shows the release before the frontend-only update, pin `web.image` to this running tag. Set `api.image` to the full new `pdf-to-markdown-api:<approved-commit-sha>-cpu` tag. Keep the shared release variable, actual frontend port binding, and existing settings and volume definitions. Use `PDF2MD_HF_OFFLINE=0` for initial provisioning. Keep re-pulling off and select **Update the stack**.

**DGX SPARK SSH TERMINAL.** After the backend becomes healthy, check the image, mounts, API proxy and service identities. Repeat these commands after the offline setting change.

```bash
diff -u <(printf '%s\n' "$pdf2md_before") <(pdf2md_snapshot)
docker inspect -f '{{.Config.Image}} {{.State.Health.Status}} {{json .Mounts}}' pdf-to-markdown-api-1
docker exec pdf-to-markdown-web-1 wget -qO- http://127.0.0.1:8080/api/health
docker exec pdf-to-markdown-web-1 wget -qO- http://127.0.0.1:8080/api/engines
```

**MACBOOK TERMINAL.** Prepare public validation files for the browser:

```bash
pdf2md_fixtures="$(mktemp -d)"
curl -fsSL https://pubs.usgs.gov/fs/2011/3001/pdf/fs2011-3001.pdf \
  -o "$pdf2md_fixtures/streamgage.pdf"
backend/.venv/bin/python backend/tests/smoke_docling_cpu.py \
  --write-scan "$pdf2md_fixtures/inspection-scan.pdf"
printf '%s\n' "$pdf2md_fixtures"
```

**WEB BROWSER.** Open the app at its existing address. Convert both files and check that every page appears, the scan reads “INSPECTION REPORT,” the USGS figures render, and the ZIPs contain the corresponding Markdown, metadata and assets. On the Spark, check the production cache with `docker exec pdf-to-markdown-api-1 ls -ln /home/pdf2md/.cache/rapidocr`. In Portainer, set `PDF2MD_HF_OFFLINE=1` and update the same stack with re-pulling off. Repeat both browser conversions and verify that an earlier job still exports.

Hugging Face offline mode does not restrict RapidOCR's ModelScope downloads. An absent or invalid OCR weight can still trigger a network request. The network-disabled smoke run checks cache reuse for these fixtures. The deployed bridge retains its normal network behavior.

**ROLLBACK IN PORTAINER.** Restore `api.image` to `pdf-to-markdown-api:e6471e9f568271ae00e5bb327c6a3ab692c30226-cpu` and restore the pre-update offline value if needed. Update the existing stack with re-pulling off, retain both volumes, and repeat the identity and health checks. This previous image can still encounter the original OCR permission error.

### Remove the application

**PORTAINER WEB INTERFACE.** To remove the application, select only `pdf-to-markdown` in **Stacks** and click **Remove**. This removes the pilot containers and network. Leave any volume-deletion option off.

**DGX SPARK SSH TERMINAL.** Expect no pilot containers or bridge and both volumes still present:

```bash
docker ps -a --filter label=com.docker.compose.project=pdf-to-markdown
docker network ls --filter label=com.docker.compose.project=pdf-to-markdown
docker volume inspect --format '{{.Name}}' pdf-to-markdown_data pdf-to-markdown_models
```

Volume deletion permanently removes pilot data or cached models. Recreating the stack under the same name reuses its volumes while they exist. Retained jobs remain subject to expiry.

## Pilot limits

This is an unauthenticated operator-only service. Keep the SSH tunnel and use approved nonsensitive files. The API runs one conversion at a time alongside its own HTTP process. Container limits constrain overall CPU and RAM. Hard per-job timeouts, native parser isolation, temporary disk quotas, enforced outbound blocking, and CUDA qualification are subsequent work.
