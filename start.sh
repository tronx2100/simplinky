#!/usr/bin/env bash
# Startet Simplinky direkt aus dem Quellcode (eigene uv-venv, kein Build nötig).
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v uv >/dev/null 2>&1; then
    echo "uv fehlt – installieren mit:  curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
    exit 1
fi

# venv anlegen bzw. aktualisieren (still, außer bei Fehlern)
uv sync --quiet

exec uv run --quiet simplinky "$@"
