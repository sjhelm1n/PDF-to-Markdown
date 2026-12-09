# PDF to Markdown — Docling starter

Apache-2.0-licensed starter for a self-hosted PDF-to-Markdown review workspace, designed for preparing maintenance manuals for **manual** upload to Open WebUI.

## Included

- React/Vite SPA: drag-and-drop PDF, Docling convert, source PDF preview, Markdown review/edit, save, ZIP download.
- FastAPI: file uploads, single-process background conversion, disk-based JSON job state, export API.
- Docling: locally executed conversion, referenced PNG files, a separate image index, per-page Markdown extraction for linked **page navigation**.
- No database, no cloud AI, no image descriptions, no Open WebUI integration.
- The engine selector uses `GET /api/engines` for capabilities and availability. Docling is the default. Nemotron 3.5 Parse appears as an unavailable placeholder.

## Local development

Use these steps to run FastAPI and Vite from a source checkout. For a container deployment on DGX Spark, skip to [Docker and DGX Spark](#docker-and-dgx-spark).

### First-time setup

Start in the repository root, the directory containing `backend/` and `frontend/`. Use Node.js 22 with npm. Create the backend environment once using the instructions for your platform.

- **Intel Mac** (where `uname -m` prints `x86_64`). Follow the [Intel Mac setup](docs/local-validation.md#intel-mac-setup) to create `backend/.venv` with Python 3.12 and the compatible CPU packages.
- **Linux AMD64 or ARM64.** With Python 3.12 installed, use the hash-pinned CPU lock.

  ```bash
  python3.12 -m venv backend/.venv &&
    backend/.venv/bin/python -m pip install --require-hashes --only-binary=:all: \
      --extra-index-url https://download.pytorch.org/whl/cpu -r backend/requirements-linux-cpu.lock
  ```

- **Apple Silicon Mac.** With Python 3.12 installed, use the standard requirements.

  ```bash
  python3.12 -m venv backend/.venv &&
    backend/.venv/bin/python -m pip install -r backend/requirements.txt
  ```

- **Windows PowerShell.** With Python 3.12 and the Python launcher installed, run `py -3.12 -m venv backend/.venv` followed by `& .\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt`.

Then install the frontend dependencies from the repository root.

```bash
npm --prefix frontend ci
```

### Start the app

In terminal 1, start FastAPI from the repository root. Calling `.venv/bin/python` directly makes environment activation optional. `APP_DATA=./data` stores jobs under `backend/data/`, and `DOCLING_DEVICE=cpu` selects CPU conversion.

```bash
cd backend
APP_DATA=./data DOCLING_DEVICE=cpu \
  .venv/bin/python -m uvicorn app.main:app --reload --reload-dir app --port 8000
```

In Windows PowerShell, use the following from the repository root.

```powershell
Set-Location backend
$env:APP_DATA = './data'
$env:DOCLING_DEVICE = 'cpu'
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --reload-dir app --port 8000
```

Wait for Uvicorn to report `Application startup complete`. Leave it running and start Vite from the repository root in terminal 2.

```bash
cd frontend
npm run dev
```

Open [http://localhost:5173](http://localhost:5173) and look for Docling in the engine selector. Keep both terminals running while using the app. The first conversion may download model files if the cache is empty.

If Vite logs `ECONNREFUSED`, check the FastAPI terminal and verify that [the direct engine endpoint](http://127.0.0.1:8000/api/engines) returns JSON. Then reload the page or use `curl -fsS http://127.0.0.1:5173/api/engines` to check the proxy.

### Upload and job limits

Set these environment variables for FastAPI. Compose passes them to the API and uses the same request-body values for Nginx. Sizes are in bytes and times are in seconds. All values are positive integers except the pending-job count, which also accepts `0`.

| Variable | Default | Effect |
| --- | --- | --- |
| `MAX_PDF_BYTES` | `104857600` | 100 MiB for the PDF itself. |
| `PDF2MD_MAX_PDF_PAGES` | `25` | Inclusive PDF page limit, checked before inference. |
| `PDF2MD_MAX_UPLOAD_REQUEST_BYTES` | `105906176` | 101 MiB for the entire multipart request. In direct local development, the default is `MAX_PDF_BYTES` plus 1 MiB. Set both explicitly in Compose when changing the upload limit. |
| `PDF2MD_MAX_EDIT_REQUEST_BYTES` | `25165824` | 24 MiB for edit JSON. Decoded Markdown has a separate 20 MiB limit. |
| `PDF2MD_MAX_PENDING_JOBS` | `2` | Uploads, validation and waiting jobs share admission capacity with one running conversion. A full queue returns HTTP 429. |
| `PDF2MD_MAX_STORAGE_BYTES` | `2147483648` | 2 GiB of retained job files under `APP_DATA`. Uploads or edits can receive HTTP 507 if space is unavailable. |
| `PDF2MD_RETENTION_SECONDS` | `604800` | Seven days from a terminal job state. Export jobs you want to retain before expiry. |
| `PDF2MD_CLEANUP_INTERVAL_SECONDS` | `60` | How often the app sweeps expired jobs. Active jobs and files being served are held until their work ends. |

Run one API process and one conversion worker. Older startup scripts may keep `PDF2MD_CONVERSION_WORKERS=1`. The app rejects other values. Job storage is an application budget for retained files. Temporary request and ZIP spools and native work during conversion still need an operating-system or container storage limit. Encrypted, malformed and over-page-limit PDFs return HTTP 422. Oversized HTTP bodies return HTTP 413.

### Engine configuration and checks

Set `PDF2MD_ENGINES` on the API service to a comma-separated list of engine IDs. Unset allows both registered IDs, `docling` and `nemotron`. An empty value disables both. Discovery checks Docling's local runtime imports. Model initialization remains part of conversion.

From the repository root, after installing the existing backend and frontend requirements:

```bash
(cd backend && .venv/bin/python -m unittest discover -s tests -v)
(cd frontend && npm run build)
```

The default backend suite uses fixture adapters for fast coverage. Set `PDF2MD_TEST_PDF` to an absolute path to a real multipage PDF containing figures to include the CPU Docling integration tests. Install Docling and provision its model artifacts first. Optionally set `PDF2MD_TEST_FIGURE_REFERENCE` to a label found in the chosen source PDF.

```bash
(cd backend && PDF2MD_TEST_PDF=/absolute/path/to/technical.pdf .venv/bin/python -m unittest discover -s tests -v)
```

With Vite and a CPU FastAPI backend running, use the browser suite to verify the same workflow through the UI. It requires [agent-browser](https://agent-browser.dev/) with Chromium. Set `AGENT_BROWSER_BIN` if the executable is outside your PATH. Setting `PDF2MD_BROWSER_URL` overrides the default of `http://127.0.0.1:5173`.

```bash
PDF2MD_TEST_PDF=/absolute/path/to/technical.pdf npm --prefix frontend run test:browser
```

Without `PDF2MD_TEST_PDF`, the real conversion tests are explicitly skipped.

### Conversion benchmarks

Run each representative PDF in a separate process to measure one cold conversion and five subsequent conversions with the same worker. Use the same document, options, and model cache for comparisons.

```bash
(cd backend && PYTHONPATH=. DOCLING_DEVICE=cpu DOCLING_NUM_THREADS=4 \
  .venv/bin/python tests/benchmark_conversion.py /absolute/path/to/technical.pdf)
```

The benchmark reports stage timings, process peak RSS, ZIP time, and output checksums. The browser test reports time until the Markdown preview appears. See the [local validation report](docs/local-validation.md) for measurements and the [DGX Spark runbook](docs/dgx-spark.md) for target checks.

## Docker and DGX Spark

Docker starts FastAPI and Nginx inside the containers. For a local CPU deployment with Docker and Compose installed, run from the repository root.

```bash
docker compose up --build -d
docker compose ps
```

Check startup with `curl -fsS http://127.0.0.1:8085/api/engines`. If the containers are still starting, wait and retry. Once it returns JSON, open [http://127.0.0.1:8085](http://127.0.0.1:8085). Set `PDF2MD_WEB_PORT` to a free host port and `PDF2MD_WEB_BIND` to the appropriate LAN IP or `127.0.0.1` for local-only access. Use the configured address in the browser and API check. The API stays on the stack's internal network.

For first use on DGX Spark, start with the [host preflight and Portainer deployment commands](docs/dgx-spark.md#host-preflight). Build the native ARM64 CPU stack first, then use the runbook's CUDA checks if enabling GPU acceleration.

## Important limitations for the first iteration

- Resize the review panes by dragging the divider or focusing it and pressing the arrow keys. With **Linked page navigation** enabled, either pane can switch the current page. Scrolling is approximate within the linked page. Precise alignment of individual elements is planned.
- With linked navigation on, **Edit Markdown** follows the current PDF page when the page excerpts reproduce the full Markdown exactly. **Preview** shows that page's current draft. Save and ZIP export include edits from every page. Turn off linked navigation to edit the full document. Full-document edits pause linking because their page boundaries can move.
- Refresh restores the active PDF and last saved Markdown in the same tab. A browser exit warning protects unsaved or in-progress changes. For a restored draft without a verified page mapping, the app opens the full Markdown.
- New Docling conversions place associated captions before or after their figures using source PDF positions. Captions that Docling cannot associate or position retain the converter's ordering.
- New Docling conversions omit recognized page headers and footers, matching copies in the same margin on other pages, and standalone `Page X of Y` counters that match the PDF pagination. Ambiguous margin text and technical footnotes stay available for review.
- The `image-index.json` records figure IDs, PNG sizes and checksums, and available source pages, bounding boxes, and caption text. Unknown provenance is represented by `null`.
- PNG export is lossless *after extraction/rasterization*. Original JPEG pixels may already be lossy; vector schematics are rasterized at configurable resolution (`images_scale=3.0`).
- This is a **single-user / trusted-LAN starter**. Wider access requires authentication, HTTPS and network policy. Treat untrusted PDFs as a parser-isolation requirement even with upload, storage and retention controls in place.
- Each worker initializes its Docling converter on demand and reuses it for subsequent jobs. ZIP generation verifies the PNG bytes and stores them without a second compression pass. Archives spill to disk above the in-memory spool threshold.
- The frontend uses `package-lock.json`. The Linux API images install hash-pinned Python wheels from separate CPU and CUDA 13.0 locks for Python 3.12 on AMD64 and ARM64. Native image and GPU qualification are Spark checks. The Intel Mac test uses a separate CPU environment where `docling-parse` and Pillow share a patched OpenJPEG build. [Local validation](docs/local-validation.md) · [DGX Spark runbook](docs/dgx-spark.md).

## Export content

```
converted-document.zip
├── manual.md          # edited full document
├── metadata.json      # source, engine, edit state, and checksums
├── image-index.json   # filenames and image inventory
└── images/
    └── Pump-Service-Manual-fig-*.png
```

For `Pump Service Manual.pdf`, new Docling conversions name figures `images/Pump-Service-Manual-fig-000001.png`, `images/Pump-Service-Manual-fig-000002.png`, and so on in source traversal order. The prefix preserves letters, digits, and case, replaces spaces and unsafe punctuation with hyphens, and is limited to 100 UTF-8 bytes. If the name has no usable letters or digits, the prefix is `document`. Markdown uses the same relative paths as the ZIP. Reconversion applies the current naming convention.

**Uploading Markdown to Open WebUI does not automatically guarantee image resolution or image routing.** Preserve the ZIP and arrange image serving separately as part of the Maintenance Copilot's retrieval architecture.

## Licensing

Application source: Apache License 2.0. Docling and model weights maintain their own licenses; these are not redistributed in this source archive.
