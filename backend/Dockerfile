FROM python:3.12-slim-bookworm
ARG PDF2MD_TORCH_BUILD=default
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY requirements-linux-cpu.lock requirements-linux-cu130.lock ./
RUN case "$PDF2MD_TORCH_BUILD" in \
      default) pip install --no-cache-dir --require-hashes --only-binary=:all: \
               --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-linux-cpu.lock ;; \
      cu130) pip install --no-cache-dir --require-hashes --only-binary=:all: \
             --extra-index-url https://download.pytorch.org/whl/cu130 -r requirements-linux-cu130.lock ;; \
      *) echo "PDF2MD_TORCH_BUILD must be default or cu130" >&2; exit 1 ;; \
    esac && pip check
COPY app ./app
RUN groupadd --gid 10001 pdf2md && useradd --uid 10001 --gid 10001 --create-home pdf2md \
    && install -d -m 0750 -o pdf2md -g pdf2md /data /home/pdf2md/.cache \
    && touch /data/.volume-seed /home/pdf2md/.cache/.volume-seed
ENV APP_DATA=/data HOME=/home/pdf2md XDG_CACHE_HOME=/home/pdf2md/.cache PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
ENV PDF2MD_RAPIDOCR_MODEL_DIR=/home/pdf2md/.cache/rapidocr
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
