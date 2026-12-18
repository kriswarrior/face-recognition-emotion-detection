import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import platform
import shutil
import statistics
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
import zipfile
from .config import ROOT, data_dir, model_dir, load_settings
from .db import Store
from .vision import FILES, Engine, decode_image


def download(pack, accepted):
    if not accepted:
        raise ValueError("Los pesos de InsightFace son para investigación no comercial. Usa --accept-research-license para confirmar ese uso.")
    destination = model_dir() / pack
    expected = FILES[pack]
    if all((destination / f).is_file() for f in expected):
        print(f"Modelos presentes: {destination}")
        return
    model_dir().mkdir(parents=True, exist_ok=True)
    urls = [f"https://github.com/deepinsight/insightface/releases/download/{tag}/{pack}.zip"
            for tag in ("model-zoo", "v0.7")]
    with tempfile.TemporaryDirectory(prefix="download-", dir=model_dir()) as work:
        archive = Path(work) / "models.zip"
        for index, url in enumerate(urls):
            print(f"Descargando {pack} desde {url}", flush=True)
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "FaceRegistry/1.0"})
                with urllib.request.urlopen(request, timeout=60) as response, archive.open("wb") as output:
                    total = 0
                    last = -1
                    while chunk := response.read(1024 * 1024):
                        total += len(chunk)
                        if total > 600 * 1024 * 1024:
                            raise ValueError("El archivo excede el límite de 600 MB")
                        output.write(chunk)
                        if total // (25 * 1024 * 1024) != last:
                            print(f"  {total // (1024 * 1024)} MB recibidos", flush=True)
                            last = total // (25 * 1024 * 1024)
                break
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if index == len(urls) - 1:
                    raise RuntimeError("No se pudieron descargar los modelos. Comprueba Internet/DNS y vuelve a ejecutar ./instalar.sh. También puedes copiarlos manualmente; consulta docs/INSTALACION.md.") from exc
        extracted = Path(work) / "pack"
        extracted.mkdir()
        with zipfile.ZipFile(archive) as z:
            manifest = {"pack": pack, "source": url, "research_only": True, "sha256": {}}
            for filename in expected:
                entries = [info for info in z.infolist() if Path(info.filename).name == filename]
                if len(entries) != 1 or not 10_000 < entries[0].file_size < 500 * 1024 * 1024:
                    raise ValueError(f"Archivo de modelo ausente o no válido: {filename}")
                # Never extract archive paths: only two explicitly allowed file names.
                target = extracted / filename
                with z.open(entries[0]) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
                manifest["sha256"][filename] = hashlib.sha256(target.read_bytes()).hexdigest()
        (extracted / "manifest.local.json").write_text(json.dumps(manifest, indent=2) + "\n")
        if destination.exists():
            # A partial installation is preserved as a uniquely named recovery directory.
            recovery = destination.with_name(pack + f".partial-{time.time_ns()}")
            destination.rename(recovery)
            print(f"Instalación incompleta anterior conservada en {recovery}")
        extracted.rename(destination)
    print(f"Modelos listos: {destination}")


def doctor():
    import importlib.metadata
    import onnxruntime as ort
    ort.disable_telemetry_events()
    result = {"python": platform.python_version(), "system": platform.platform(),
              "cpu_threads": __import__("os").cpu_count(), "data_dir": str(data_dir()),
              "models_dir": str(model_dir()), "available_providers": ort.get_available_providers()}
    for package in ("fastapi", "numpy", "Pillow", "onnxruntime", "onnxruntime-gpu", "uvicorn"):
        try:
            result[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            pass
    try:
        cuda = ctypes.CDLL("libcuda.so.1")
        result["cuda_driver_init_code"] = cuda.cuInit(0)
        count = ctypes.c_int()
        if result["cuda_driver_init_code"] == 0:
            cuda.cuDeviceGetCount(ctypes.byref(count))
            result["cuda_devices"] = count.value
    except OSError:
        result["cuda_driver"] = "No accesible"
    result["video_devices"] = [{"device": str(p), "name": (p / "name").read_text().strip()}
                               for p in Path("/sys/class/video4linux").glob("video*") if (p / "name").exists()]
    settings = load_settings()
    result["model_files"] = {name: (model_dir() / settings.model_pack / name).is_file()
                             for name in FILES[settings.model_pack]}
    print(json.dumps(result, indent=2, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description="Face Registry · Laboratorio facial local")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Abrir la aplicación local")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--no-browser", action="store_true")
    fetch = commands.add_parser("download", help="Descargar pesos para investigación personal")
    fetch.add_argument("--pack", choices=tuple(FILES), default=None)
    fetch.add_argument("--accept-research-license", action="store_true")
    commands.add_parser("doctor", help="Diagnóstico del entorno sin activar la webcam")
    commands.add_parser("verify", help="Cargar modelos y ejecutar una inferencia inicial")
    commands.add_parser("download-emotions", help="Descargar el modelo oficial de expresiones EmotiEffLib")
    commands.add_parser("verify-emotions", help="Verificar y ejecutar el modelo de expresiones en CPU")
    backup = commands.add_parser("backup", help="Copia SQLite consistente con el servidor abierto")
    backup.add_argument("--output", type=Path)
    benchmark = commands.add_parser("benchmark", help="Medir inferencia real sobre una imagen JPEG/PNG")
    benchmark.add_argument("--image", type=Path, required=True)
    benchmark.add_argument("--iterations", type=int, default=20)
    benchmark.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "download":
            download(args.pack or load_settings().model_pack, args.accept_research_license)
        elif args.command == "doctor":
            doctor()
        elif args.command == "download-emotions":
            from .emotions import download_model
            print(f"Modelo de expresiones listo: {download_model(model_dir())}")
        elif args.command == "verify-emotions":
            from .emotions import EmotionAnalyzer, MODEL_NAME
            analyzer = EmotionAnalyzer(model_dir(), load_settings().inference_threads)
            analyzer.load()
            analyzer.close()
            print(json.dumps({"state": "ready", "model": MODEL_NAME, "provider": "CPU"}))
        elif args.command == "verify":
            engine = Engine(load_settings(), model_dir())
            print(json.dumps({"state": "ready", "provider": engine.provider,
                              "model_key": engine.model_key, "warning": engine.warning}, indent=2))
        elif args.command == "backup":
            if not (data_dir() / "registry.sqlite3").exists():
                raise ValueError("Todavía no existe una base de datos")
            output = args.output or data_dir() / ("backup-" + time.strftime("%Y%m%d-%H%M%S") + ".sqlite3")
            if output.exists():
                raise ValueError("El archivo de destino ya existe; elige otra ruta")
            output.parent.mkdir(parents=True, exist_ok=True)
            Store(data_dir() / "registry.sqlite3").backup(output)
            output.chmod(0o600)
            print(f"Copia creada: {output}")
        elif args.command == "benchmark":
            if not 1 <= args.iterations <= 1000:
                raise ValueError("iterations debe estar entre 1 y 1000")
            image = decode_image(args.image.read_bytes())
            engine = Engine(load_settings(), model_dir())
            engine.detect(image)
            durations, counts = [], []
            for _ in range(args.iterations):
                started = time.perf_counter()
                counts.append(len(engine.detect(image)))
                durations.append((time.perf_counter() - started) * 1000)
            result = {"provider": engine.provider, "model_key": engine.model_key, "iterations": args.iterations,
                      "faces": counts, "median_ms": round(statistics.median(durations), 2),
                      "p95_ms": round(sorted(durations)[int((len(durations)-1)*.95)], 2),
                      "note": "Inferencia sobre imagen fija; no equivale al FPS completo de la webcam"}
            text = json.dumps(result, indent=2)
            print(text)
            if args.output:
                args.output.write_text(text + "\n")
        elif args.command == "serve":
            import uvicorn
            if not 1024 <= args.port <= 65535:
                raise ValueError("El puerto debe estar entre 1024 y 65535")
            print(f"\nFace Registry: http://localhost:{args.port}\nDetener: Ctrl+C\n", flush=True)
            if not args.no_browser:
                timer = threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{args.port}"))
                timer.daemon = True
                timer.start()
            uvicorn.run("face_detector.main:app", host="127.0.0.1", port=args.port, workers=1,
                        ws_max_size=1_500_000, ws_max_queue=1, access_log=False, log_level="info")
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
