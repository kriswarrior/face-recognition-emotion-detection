# Security Policy / Política de seguridad

## Supported versions

Only the latest release on the `main` branch receives security fixes.

## Reporting a vulnerability

Please **do not open a public issue** for security problems.
Use GitHub's private reporting instead: **Security → Report a vulnerability** on this repository
(<https://github.com/kriswarrior/face-recognition-emotion-detection/security/advisories/new>).

Include the affected version/commit, steps to reproduce and the impact. You can expect an initial
answer within a few days. Reports about biometric-data exposure, request forgery against the local
server, unsafe URL/FFmpeg handling or path traversal are especially welcome.

## Threat model in brief

Face Registry is designed as a **single-user, local-only** tool:

- The server binds to `127.0.0.1` and rejects other hosts and cross-origin requests.
- Write requests require the `X-Local-App` header; bodies and uploads are size-bounded.
- Responses carry a strict Content-Security-Policy; the UI loads no remote resources.
- Network-camera URLs are validated (only `rtsp`, `rtsps`, `http`, `https`) before reaching FFmpeg.
- Biometric data (`data/`) and model weights (`models/`) are never part of the repository.

It is **not** hardened for exposure to a LAN or the Internet. Never run it on `0.0.0.0` or behind a public proxy.

## For users: keep your data out of Git

`data/`, `models/`, `config.local.json`, `*.sqlite3` and backups are git-ignored. If you fork this project,
never commit your database, photos of people or diagnostics output (`./iniciar.sh doctor` prints local paths and device names).

---

## Informar de una vulnerabilidad

No abras un *issue* público. Usa **Security → Report a vulnerability** en este repositorio.
La aplicación está pensada para uso local por una sola persona y **no** debe exponerse a una red.
