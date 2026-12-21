# CPU-only image for the document QA service. Build and run notes in docs/02-ARCHITECTURE.md.
# Verified 2026-12-21: builds (3.1 GB), runs as uid 10001, loads a persisted index.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf \
    OPENBLAS_NUM_THREADS=1 \
    DOCU_DATA_DIR=/data \
    PORT=8080

# fonts-liberation: Vietnamese legal PDFs reference non-embedded Times New Roman. Without
# any font the page images fed to Docling's layout model lose that text and the parse
# collapses (287 instead of 1169 blocks, retrieval MRR@5 -0.08; docs/benchmarks, round 26).
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 fontconfig fonts-liberation \
 && fc-cache -f \
 && fc-match "Times New Roman" | grep -qi liberation \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src

# CPU wheels of torch/torchvision first (a CUDA torchvision breaks Docling imports).
# Behind a TLS-inspecting proxy, pass its CA without baking it into the image:
#   docker build --secret id=ca,src=/path/to/ca-bundle.crt .
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then \
      export PIP_CERT=/run/secrets/ca SSL_CERT_FILE=/run/secrets/ca REQUESTS_CA_BUNDLE=/run/secrets/ca; \
    fi; \
    pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision \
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
