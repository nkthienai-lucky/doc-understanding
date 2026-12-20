#!/usr/bin/env bash
# Local gate for doc-understanding; CI runs exactly this script.
# M0 (docs-only): docs checker. From M1, add ruff / mypy --strict / pytest here.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

python3 ops/check_docs.py --self-test
python3 ops/check_docs.py
