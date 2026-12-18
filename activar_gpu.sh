#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
umask 077
export ORT_DISABLE_TELEMETRY=1
if [[ ! -x .venv/bin/python ]]; then printf 'Primero ejecuta ./instalar.sh\n' >&2; exit 1; fi
if command -v uv >/dev/null 2>&1; then
  uv pip install --python .venv/bin/python 'onnxruntime-gpu[cuda,cudnn]==1.31.1'
  uv pip uninstall --python .venv/bin/python onnxruntime
  uv pip install --python .venv/bin/python --reinstall-package onnxruntime-gpu 'onnxruntime-gpu[cuda,cudnn]==1.31.1'
else
  .venv/bin/python -m pip install 'onnxruntime-gpu[cuda,cudnn]==1.31.1'
  .venv/bin/python -m pip uninstall -y onnxruntime
  .venv/bin/python -m pip install --force-reinstall --no-deps 'onnxruntime-gpu==1.31.1'
fi
printf '\nRuntime GPU instalado. Reinicia ./iniciar.sh y comprueba que la interfaz muestra CUDA.\n'
.venv/bin/python -m face_detector doctor
