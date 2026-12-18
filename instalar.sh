#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
umask 077
export ORT_DISABLE_TELEMETRY=1
printf '\nFace Registry · Instalación\n\n'
if [[ ! -x .venv/bin/python ]]; then
  if command -v python3.12 >/dev/null 2>&1; then
    if command -v uv >/dev/null 2>&1; then
      uv venv --python python3.12 .venv
    else
      python3.12 -m venv .venv
    fi
  else
    printf 'Instala Python 3.12 y vuelve a ejecutar este archivo. Consulta docs/INSTALACION.md.\n' >&2
    exit 1
  fi
fi
if ! .venv/bin/python -c 'import fastapi, uvicorn, websockets, numpy, PIL, onnxruntime' 2>/dev/null; then
  if command -v uv >/dev/null 2>&1; then
    uv pip install --python .venv/bin/python -r requirements.lock
  else
    .venv/bin/python -m pip install -r requirements.lock
  fi
fi
if command -v uv >/dev/null 2>&1; then
  uv pip install --python .venv/bin/python --no-deps -r requirements-emotions.txt
else
  .venv/bin/python -m pip install --no-deps -r requirements-emotions.txt
fi
if [[ ! -f config.local.json ]]; then cp config.example.json config.local.json; fi
.venv/bin/python -m face_detector download --accept-research-license
.venv/bin/python -m face_detector download-emotions
.venv/bin/python -m face_detector verify-emotions
.venv/bin/python -m face_detector verify
printf '\nInstalación completada. Inicia con: ./iniciar.sh\n'
