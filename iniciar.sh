#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
umask 077
export ORT_DISABLE_TELEMETRY=1
if [[ ! -x .venv/bin/python ]]; then
  printf 'Primero ejecuta: ./instalar.sh\n' >&2
  exit 1
fi
if [[ $# -eq 0 || "${1:-}" == --* ]]; then
  exec .venv/bin/python -m face_detector serve "$@"
else
  exec .venv/bin/python -m face_detector "$@"
fi
