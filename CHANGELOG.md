# Changelog

All notable changes to this project are documented here. Format based on [Keep a Changelog](https://keepachangelog.com/).

## [1.0.0] - 2026-12-18

### Added
- Multi-face detection (SCRFD) and recognition (ArcFace) with ONNX Runtime on CPU or CUDA.
- Persistent SQLite gallery with permanent person IDs, multiple samples per person and appearance history with retention and CSV export.
- Real-time facial expression recognition (8 classes) with EmotiEffLib, opt-in and loaded on demand.
- Photo/folder import with manual multi-face review, and RTSP/HTTP(S) camera sources via FFmpeg.
- Local-only hardened web server (loopback binding, origin checks, CSP, bounded bodies).
- CLI: `serve`, `download`, `verify`, `doctor`, `backup`, `benchmark`.
- 86 automated tests and GitHub Actions CI.
