#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
export ORT_DISABLE_TELEMETRY=1
if ! .venv/bin/python -c 'import pytest,httpx' 2>/dev/null; then
  printf 'Instala dependencias de prueba: uv pip install --python .venv/bin/python -r requirements-dev.txt\n' >&2
  exit 1
fi
.venv/bin/python -m pytest -q tests "$@"
node --check face_detector/static/app.js
node --check face_detector/static/api.js
.venv/bin/python scripts/check_static.py
bash -n instalar.sh iniciar.sh activar_gpu.sh probar.sh
