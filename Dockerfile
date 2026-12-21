# CPU-only image for the document QA service. Build and run notes in docs/02-ARCHITECTURE.md.
# NOTE: not built in CI yet; verify with `docker build .` before relying on it.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf \
    DOCU_DATA_DIR=/data \
    PORT=8080

RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src

# CPU wheels of torch/torchvision first (a CUDA torchvision breaks Docling imports) (the default index pulls CUDA builds).
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision \
 && pip install ".[service,models,parse]"

RUN useradd --system --uid 10001 docu \
 && mkdir -p /data /opt/hf \
 && chown -R docu /data /opt/hf
USER docu
VOLUME ["/data"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=120s \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"

# One worker: the models and the index live in this process.
CMD ["python", "-m", "docu.serve"]
