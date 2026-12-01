#!/usr/bin/env bash
# Regenerate the web client's API types from the FastAPI schema.
# Run after any change to api/src/fluxlab_api/schema or the routes.
set -euo pipefail
cd "$(dirname "$0")/.."

uv run python tools/export_openapi.py
pnpm --dir web gen:types
