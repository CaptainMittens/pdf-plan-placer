#!/bin/bash
# The checks that must pass before a push: style, security and every test.
# The tests need the Python of QGIS, with PyMuPDF. Name it in QGIS_PYTHON.
set -euo pipefail
cd "$(dirname "$0")/.."
python=${QGIS_PYTHON:-.deps/cmp34.sh}
uvx ruff check .
uvx ruff format --check .
uvx bandit -q -r pdf_plan_placer
"$python" -m unittest discover -t . -s tests
