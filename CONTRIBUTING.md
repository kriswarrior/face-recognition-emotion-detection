# Contributing

Thanks for your interest! / ¡Gracias por tu interés!

## Setup

```bash
./instalar.sh                                                        # runtime + models
uv pip install --python .venv/bin/python -r requirements-dev.txt     # test tools (or use pip)
./probar.sh                                                          # must pass before opening a PR
```

Node.js is only needed for the JavaScript syntax check (`node --check`) run by `probar.sh`.

## Guidelines

- Keep changes focused; add or update tests in `tests/` (they use a fake engine, so no model weights are needed).
- Never commit personal data: face photos, `data/`, `models/`, `config.local.json`, SQLite files, diagnostics output or screenshots of real people.
- Keep the app local-first: no telemetry, no CDN, no external face APIs.
- Pin new dependencies in `requirements.lock` / `requirements*.txt`.
- Code and API names are in English; user-facing UI text and docs are currently in Spanish. English translations of the docs are welcome.

## Pull requests

1. Fork and create a branch from `main`.
2. Make sure `./probar.sh` passes (CI runs the same checks).
3. Describe what changed and why; link related issues.

By contributing you agree that your contributions are licensed under the MIT License.
