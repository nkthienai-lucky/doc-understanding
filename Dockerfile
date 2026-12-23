# CPU-only image for the document QA service. Build and run notes in docs/02-ARCHITECTURE.md.
# Verified 2026-12-21: builds (3.1 GB), runs as uid 10001, loads a persisted index.
# Base image pinned by digest (python:3.12-slim, index digest looked up on Docker Hub 2026-12-23).
# Update: re-resolve the digest of the tag (docker buildx imagetools inspect python:3.12-slim),
# rebuild, run the CI "image" job, then replace the digest below.
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14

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
COPY pyproject.toml uv.lock README.md ./
COPY src ./src

# Dependencies come from uv.lock (same lock as .github/workflows/audit.yml), installed with
# hashes. torch/torchvision are installed first from the CPU index at the locked versions
# (a CUDA torchvision breaks Docling imports) and are left out of the export together with
# the CUDA packages the lock lists for them. uv is only used to export, then removed.
# When uv.lock changes to another torch/torchvision version, update the two pins below.
# Behind a TLS-inspecting proxy, pass its CA without baking it into the image:
#   docker build --secret id=ca,src=/path/to/ca-bundle.crt .
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then \
      export PIP_CERT=/run/secrets/ca SSL_CERT_FILE=/run/secrets/ca REQUESTS_CA_BUNDLE=/run/secrets/ca; \
    fi; \
    pip install --index-url https://download.pytorch.org/whl/cpu "torch==2.16.0+cpu" "torchvision==0.29.2+cpu" \
 && pip install "uv==0.11.32" \
 && uv export --frozen --extra service --extra models --extra parse --no-emit-project \
      --no-emit-package torch --no-emit-package torchvision --no-emit-package triton \
      --no-emit-package cuda-bindings --no-emit-package cuda-pathfinder --no-emit-package cuda-toolkit \
      $(for p in cublas cuda-cccl cuda-cupti cuda-nvrtc cuda-runtime cudnn-cu13 cufft cufile cusolver cusparse cusparselt-cu13 nccl-cu13 nvjitlink nvshmem-cu13 nvtx; do printf -- '--no-emit-package nvidia-%s ' "$p"; done) \
      -o /tmp/requirements.txt \
 && pip install --require-hashes --no-deps -r /tmp/requirements.txt \
 && pip install --no-deps . \
 && pip uninstall -y uv \
 && rm -f /tmp/requirements.txt

RUN useradd --system --uid 10001 docu \
 && mkdir -p /data /opt/hf \
 && chown -R docu /data /opt/hf
USER docu
# /data: persisted index. /opt/hf (HF_HOME): model cache; mount a volume there to avoid
# re-downloading models on each new container (see docs/04-VAN-HANH.md, section 1).
VOLUME ["/data", "/opt/hf"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=120s \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"

# One worker: the models and the index live in this process.
CMD ["python", "-m", "docu.serve"]
