# Face Registry — Face Recognition & Real-Time Emotion Detection

[![CI](https://github.com/kriswarrior/face-recognition-emotion-detection/actions/workflows/ci.yml/badge.svg)](https://github.com/kriswarrior/face-recognition-emotion-detection/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/code-MIT-green.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)
![FastAPI](https://img.shields.io/badge/FastAPI-WebSocket-009688.svg)
![ONNX Runtime](https://img.shields.io/badge/ONNX%20Runtime-CPU%20%7C%20CUDA-informational.svg)
![Privacy](https://img.shields.io/badge/privacy-100%25%20local-success.svg)

**Face Registry** is a local-first web app for **multi-face detection, face recognition over time and real-time facial emotion (expression) recognition** from a webcam, a network camera or a folder of photos. Faces are matched against a persistent **SQLite** gallery, so the app recognizes the same person across sessions, and every appearance is logged to a searchable history. Eight facial expressions are estimated live for every face on screen.

Everything runs on your machine — video, embeddings and photos never leave `localhost`.

> 🇪🇸 [Leer en español](README.es.md)

![Face Registry live camera view with real-time emotion labels](docs/images/live-camera-emotions.png)

*Live camera view (synthetic test video): one box per face, temporary IDs for unknown faces, real-time expression label per face. No real people appear in the screenshots.*

## Features

| Area | What it does |
|---|---|
| **Face detection** | SCRFD detector (InsightFace `buffalo_l`) via ONNX Runtime; several faces per frame, quality and sharpness gating |
| **Face recognition** | ArcFace 512-d embeddings, cosine matching, ambiguity margin and multi-frame confirmation to avoid flickering or false matches |
| **Recognition over time** | Permanent person IDs (`P-…`), temporary track IDs (`T-…`), multiple samples per person, appearance history with retention, CSV export |
| **Real-time emotion recognition** | EmotiEffLib (EfficientNet-B0) classifies **8 expressions**: anger, contempt, disgust, fear, happiness, neutral, sadness, surprise. Opt-in, loaded on demand, unloaded when not in use |
| **Sources** | Webcam (browser `getUserMedia`), RTSP/RTSPS/HTTP(S) streams via FFmpeg, JPG/PNG/WebP import with multi-face review |
| **Hardware** | CPU out of the box; optional NVIDIA CUDA acceleration (`./activar_gpu.sh`) |
| **Privacy & security** | Binds to `127.0.0.1` only, CSRF-style header, same-origin checks, strict CSP, bounded uploads, no CDN, no analytics, no external face APIs |
| **Engineering** | 86 automated tests, GitHub Actions CI, pinned dependencies, CLI for backup / diagnostics / benchmark |

## How it works

```mermaid
flowchart LR
    A[Webcam / RTSP / Photos] -->|JPEG frames over WebSocket| B[FastAPI]
    B --> C[SCRFD face detection]
    C --> D[ArcFace embedding]
    D --> E{Match in SQLite gallery?}
    E -->|yes, confirmed over N frames| F[Person P-…]
    E -->|no / ambiguous| G[Unknown T-…]
    C --> H[EmotiEffLib expression, opt-in]
    F --> I[(SQLite: people, samples, appearances)]
    F --> J[Browser UI: boxes, names, emotions]
    G --> J
    H --> J
```

See [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md) for the full data flow, tracking and concurrency model.

## Quick start

Requirements: Linux x86_64, Python 3.12, a modern browser. FFmpeg is optional (network cameras).

```bash
git clone https://github.com/kriswarrior/face-recognition-emotion-detection.git
cd face-recognition-emotion-detection
./instalar.sh      # creates .venv, installs pinned deps, downloads and verifies models
./iniciar.sh       # serves http://localhost:8000
```

Open **http://localhost:8000**, press *Activar cámara* (Start camera), and grant camera access to localhost. Tick **Analizar emociones faciales** to enable live emotion recognition.

Optional NVIDIA acceleration: `./activar_gpu.sh && ./iniciar.sh` — the header must say **CUDA**; otherwise it is honestly reported as CPU.

Useful commands:

```bash
./iniciar.sh doctor            # environment diagnostics (no camera access)
./iniciar.sh verify            # load models and run a first inference
./iniciar.sh backup            # consistent SQLite backup (chmod 600)
./iniciar.sh benchmark --image photo.jpg --iterations 20
./probar.sh                    # run the full test suite
```

> The user interface and documentation are in Spanish; the code, API and this README are readable in any language.

## Register and recognize someone

1. Start the camera and click **Guardar cara** (Save face) on a detected face.
2. Keep *Nueva persona* (New person), optionally enter a name, and save.
3. Add 5–10 clear samples of the same person with slight changes of angle and light.
4. After three consecutive matches the box shows the name (or permanent ID). Check **Historial** for appearances over time.

## Privacy by design

- Video frames are analysed in memory and never written to disk.
- Only the crops and embeddings you explicitly save are stored, in a local SQLite file with `600` permissions.
- Emotion scores are **not** stored in the history.
- The repository ships **no** biometric data, no model weights and no personal configuration: `data/`, `models/` and `config.local.json` are git-ignored, and the installer downloads weights straight from their official sources with SHA-256 verification.

Details: [docs/LICENCIAS_Y_DATOS.md](docs/LICENCIAS_Y_DATOS.md) · Security policy: [SECURITY.md](SECURITY.md).

## Documentation

All in-depth documentation is in [`docs/`](docs) (Spanish):

| Document | Content |
|---|---|
| [Installation](docs/INSTALACION.md) | Python, install, CUDA, offline use, troubleshooting |
| [Images & URL sources](docs/IMPORTACION_Y_FUENTES.md) | Photo/folder import, RTSP/HTTP cameras |
| [Parameters](docs/PARAMETROS.md) | Every threshold, limit and unit, plus calibration advice |
| [Architecture](docs/ARQUITECTURA.md) | Video flow, models, tracking, data and concurrency |
| [API](docs/API.md) | HTTP + WebSocket routes and examples (live OpenAPI at `/openapi.json`) |
| [Models & performance](docs/MODELOS_Y_RENDIMIENTO.md) | Model choice and how to benchmark your machine |
| [Facial expressions](docs/EMOCIONES.md) | Emotion model, labels and limits |
| [Validation](docs/VALIDACION.md) | What is tested and what is not |
| [Licenses & data](docs/LICENCIAS_Y_DATOS.md) | Weights, dependencies, retention |

## Tech stack

Python 3.12 · FastAPI · Starlette · Pydantic · Uvicorn · WebSockets · ONNX Runtime (CPU/CUDA) · InsightFace (SCRFD + ArcFace) · EmotiEffLib · SQLite · NumPy · Pillow · FFmpeg · vanilla JavaScript/Canvas (no framework, no CDN) · pytest · GitHub Actions.

## Limitations & responsible use

Face recognition is probabilistic: small, blurry, occluded or poorly lit faces may remain unknown. There is **no liveness detection** — a photograph can match. Facial expression is an estimate of a visible expression, **not the person's real emotional state**. This project is a research/learning lab and must not be used for access control, authentication or decisions about people. Only register people who have agreed to take part, and follow the privacy laws that apply to you.

## License

- **Source code:** [MIT](LICENSE).
- **Model weights are not included and have their own terms.** The InsightFace `buffalo_l` weights downloaded by the installer are for **non-commercial research use only**; EmotiEffLib weights have their own license. See [docs/LICENCIAS_Y_DATOS.md](docs/LICENCIAS_Y_DATOS.md) before any commercial use.

## Contributing

Issues and pull requests are welcome — read [CONTRIBUTING.md](CONTRIBUTING.md). To report a vulnerability, follow [SECURITY.md](SECURITY.md).

<sub>Keywords: face recognition, face detection, facial emotion recognition, facial expression recognition, real-time emotion detection, webcam, multi-face, face database, InsightFace, ArcFace, SCRFD, EmotiEffLib, ONNX Runtime, FastAPI, WebSocket, SQLite, privacy-first, local-first, computer vision.</sub>
