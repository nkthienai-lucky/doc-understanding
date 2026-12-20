#!/usr/bin/env bash
# Local gate for doc-understanding; CI runs exactly this script.
# M0: docs checker. M1: ruff / mypy --strict / pytest (unit + eval + bench logic tests).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

python3 ops/check_docs.py --self-test
python3 ops/check_docs.py

ruff format --check .
ruff check .
mypy --strict src bench tests
pytest -q
