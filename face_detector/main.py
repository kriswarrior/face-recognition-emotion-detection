import asyncio
from contextlib import asynccontextmanager
import csv
from io import StringIO
import logging
import secrets
import shutil
import threading
import time
from urllib.parse import urlsplit
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from . import __version__
from .config import ROOT, Settings, data_dir, model_dir, load_settings, save_settings
from .db import Store
from .recognition import Gallery, Session
from .vision import Engine, MAX_FRAME_BYTES, MAX_UPLOAD_BYTES, MAX_UPLOAD_PIXELS, decode_image, decode_upload
from .imports import ImportQueue, IMPORT_TTL_SECONDS, MAX_PENDING_FACES
from .sources import NetworkSource, validate_source_url
from .emotions import EmotionAnalyzer, MODEL_NAME

log = logging.getLogger("face_registry")
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def same_origin(origin, host):
    try:
        parsed = urlsplit(origin)
        return parsed.scheme in ("http", "https") and parsed.netloc == host
    except ValueError:
        return False


class PersonEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(default="", max_length=100)
    monitored: bool = True


class Enrollment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(max_length=100)
    capture_token: str = Field(max_length=100)
    name: str = Field(default="", max_length=100)
    person_id: str | None = Field(default=None, max_length=30)


class CapturePin(BaseModel):
    session_id: str = Field(max_length=100)
    capture_token: str = Field(max_length=100)


class ImportEnrollment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    import_id: str = Field(max_length=100)
    capture_token: str = Field(max_length=100)
    name: str = Field(default="", max_length=100)
    person_id: str | None = Field(default=None, max_length=30)


class EmotionToggle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(strict=True)


class Runtime:
    def __init__(self, settings, store, engine_factory):
        self.settings, self.store = settings, store
        self.engine_factory = engine_factory
        self.engine = None
        self.gallery = None
        self.sessions = {}
        self.imports = ImportQueue()
        self.guard = threading.RLock()
        self.state, self.error = "loading", ""
        self.emotions = EmotionAnalyzer(model_dir(), self.settings.inference_threads)

    def release_emotions(self):
        if not any(s.emotions_enabled for s in self.sessions.values()):
            self.emotions.close()

    def close_session(self, session):
        with self.guard:
            self.sessions.pop(session.id, None)
            self.release_emotions()

    def initialize(self):
        try:
            engine = self.engine_factory(self.settings, model_dir())
            with self.guard:
                self.engine = engine
                self.reload_gallery()
                self.state = "ready"
        except Exception as exc:
            self.state, self.error = "error", str(exc)
            log.error("Motor no disponible: %s", exc)

    def reload_gallery(self):
        if self.engine:
            self.gallery = Gallery(self.store, self.engine.model_key)
        for session in self.sessions.values():
            session.reset_confirmation()

    def process(self, session, raw):
        with self.guard:
            if session.id not in self.sessions:
                raise ValueError("Sesión cerrada")
            started = time.perf_counter()
            image = decode_image(raw)
            faces = self.engine.detect(image)
            result = session.process(faces, self.gallery, self.settings, self.store, self.engine.model_key)
            for face in result:
                face["emotion"] = None
            if session.emotions_enabled:
                try:
                    expressions = self.emotions.analyze(image, faces)
                    for face, expression in zip(result, expressions):
                        face["emotion"] = expression
                except Exception:
                    log.exception("Análisis de expresiones desactivado tras un fallo")
                    for active in self.sessions.values():
                        if active.emotions_enabled:
                            active.emotions_enabled = False
                            active.emotions_revision += 1
                            active.emotions_error = "Falló el análisis de expresiones. Puedes volver a activarlo; la cámara sigue funcionando."
                    self.release_emotions()
            return {"type": "frame", "faces": result, "width": image.width, "height": image.height,
                    "emotions": {"enabled": session.emotions_enabled, "revision": session.emotions_revision,
                                 "error": session.emotions_error},
                    "inference_ms": round((time.perf_counter() - started) * 1000, 1)}

    def save_face(self, face, model_key, name, person_id):
        # Both registration sources share exactly the same duplicate/quality rules.
        if self.state != "ready":
            raise HTTPException(503, self.error or "El motor todavía está cargando")
        if model_key != self.engine.model_key:
            raise HTTPException(409, "El modelo cambió; vuelve a procesar la imagen")
        if not face.usable:
            raise ValueError(face.reason)
        pid, _, _ = self.gallery.match(face.embedding, self.settings.similarity_threshold,
                                       self.settings.ambiguity_margin)
        if pid and pid != person_id:
            raise HTTPException(409, f"Esta cara coincide con {pid}. Selecciona esa persona para añadir la muestra.")
        result = self.store.enroll(face.embedding, face.image, model_key, face.sharpness,
                                  self.settings.max_samples_per_person, name.strip(), person_id)
        self.reload_gallery()
        return self.store.person(result)

    def analyze_import(self, raw):
        with self.guard:
            if self.state != "ready":
                raise HTTPException(503, self.error or "El motor todavía está cargando")
            self.imports.prune()
            if self.imports.count >= MAX_PENDING_FACES:
                raise HTTPException(429, "Guarda o descarta las caras pendientes antes de importar más imágenes")
            image = decode_upload(raw)
            faces = self.engine.detect(image)
            try:
                result = self.imports.stage(faces, self.engine.model_key, self.gallery, self.settings)
            except OverflowError as exc:
                raise HTTPException(429, str(exc)) from exc
            return {**result, "width": image.width, "height": image.height,
                    "face_limit": self.settings.max_faces}


def create_app(settings=None, store=None, engine_factory=Engine, network_source_factory=NetworkSource):
    runtime = Runtime(settings or load_settings(), store or Store(data_dir() / "registry.sqlite3"), engine_factory)

    @asynccontextmanager
    async def lifespan(app):
        runtime.store.purge(runtime.settings.retention_days)
        task = asyncio.create_task(asyncio.to_thread(runtime.initialize))
        yield
        await task
        with runtime.guard:
            runtime.emotions.close()

    app = FastAPI(title="Face Registry", version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None)
    app.state.runtime = runtime

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if request.url.hostname not in LOOPBACK:
            return JSONResponse({"detail": "Este servicio solo acepta localhost"}, status_code=403)
        origin = request.headers.get("origin")
        if origin and not same_origin(origin, request.headers.get("host", "")):
            return JSONResponse({"detail": "Origen no autorizado"}, status_code=403)
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if request.headers.get("x-local-app") != "1":
                return JSONResponse({"detail": "Falta la cabecera X-Local-App"}, status_code=403)
            try:
                content_length = int(request.headers.get("content-length", "0"))
            except ValueError:
                return JSONResponse({"detail": "Content-Length no válido"}, status_code=400)
            body_limit = MAX_UPLOAD_BYTES if request.url.path == "/api/imports/analyze" else 8192
            if content_length > body_limit or content_length < 0:
                return JSONResponse({"detail": "Solicitud demasiado grande"}, status_code=413)
            # Bound streamed/chunked bodies too.
            body = bytearray()
            async for chunk in request.stream():
                body.extend(chunk)
                if len(body) > body_limit:
                    return JSONResponse({"detail": "Solicitud demasiado grande"}, status_code=413)
            request._body = bytes(body)
        response = await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer", "Permissions-Policy": "camera=(self), microphone=()",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        })
        return response

    @app.exception_handler(LookupError)
    async def missing(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.get("/api/status")
    def status():
        with runtime.guard:
            runtime.imports.prune()
            return {"version": __version__, "state": runtime.state, "error": runtime.error,
                    "provider": runtime.engine.provider if runtime.engine else None,
                    "network_sources": {"available": bool(shutil.which("ffmpeg")),
                                        "protocols": ["rtsp","rtsps","http","https"]},
                    "warning": runtime.engine.warning if runtime.engine else "",
                    "model_key": runtime.engine.model_key if runtime.engine else None,
                    "settings": runtime.settings.model_dump(), "sessions": len(runtime.sessions),
                    "import_limits": {"max_file_bytes": MAX_UPLOAD_BYTES, "max_pixels": MAX_UPLOAD_PIXELS,
                                      "expires_in_seconds": IMPORT_TTL_SECONDS, "max_pending_faces": MAX_PENDING_FACES},
                    "people": len(runtime.store.people())}

    @app.get("/api/people")
    def people():
        return runtime.store.people()

    @app.patch("/api/sessions/{session_id}/emotions")
    def toggle_emotions(session_id: str, body: EmotionToggle):
        with runtime.guard:
            session = runtime.sessions.get(session_id)
            if session is None:
                raise HTTPException(409, "La cámara se desconectó; inicia otra vez la captura")
            if body.enabled:
                try:
                    runtime.emotions.load()
                except Exception as exc:
                    log.exception("No se pudo cargar EmotiEffLib")
                    raise HTTPException(503, "No se pudo cargar EmotiEffLib. Ejecuta ./instalar.sh y vuelve a intentarlo.") from exc
            session.emotions_enabled = body.enabled
            session.emotions_revision += 1
            session.emotions_error = ""
            runtime.release_emotions()
            return {"enabled": session.emotions_enabled, "revision": session.emotions_revision,
                    "model": MODEL_NAME, "provider": "CPU"}

    @app.patch("/api/people/{person_id}")
    def edit_person(person_id: str, body: PersonEdit):
        with runtime.guard:
            runtime.store.update_person(person_id, body.name.strip(), body.monitored)
            runtime.reload_gallery()
            return runtime.store.person(person_id)

    @app.delete("/api/people/{person_id}", status_code=204)
    def delete_person(person_id: str):
        with runtime.guard:
            runtime.store.delete_person(person_id)
            runtime.reload_gallery()
            return Response(status_code=204)

    @app.get("/api/people/{person_id}/samples")
    def samples(person_id: str):
        if not runtime.store.person(person_id):
            raise LookupError("Persona no encontrada")
        return runtime.store.samples(person_id)

    @app.get("/api/samples/{sample_id}/image")
    def sample_image(sample_id: str):
        image = runtime.store.sample_image(sample_id)
        if image is None:
            raise LookupError("Muestra no encontrada")
        return Response(image, media_type="image/jpeg")

    @app.delete("/api/samples/{sample_id}", status_code=204)
    def delete_sample(sample_id: str):
        with runtime.guard:
            runtime.store.delete_sample(sample_id)
            runtime.reload_gallery()
            return Response(status_code=204)

    @app.post("/api/enroll", status_code=201)
    def enroll(body: Enrollment):
        with runtime.guard:
            session = runtime.sessions.get(body.session_id)
            if not session:
                raise HTTPException(409, "La cámara se desconectó; inicia otra vez la captura")
            face, model_key = session.capture(body.capture_token)
            person = runtime.save_face(face, model_key, body.name, body.person_id)
            session.captures.pop(body.capture_token, None)
            session.pinned.pop(body.capture_token, None)
            return person

    @app.post("/api/imports/analyze")
    async def analyze_import(request: Request):
        raw = await request.body()
        return await asyncio.to_thread(runtime.analyze_import, raw)

    @app.post("/api/imports/enroll", status_code=201)
    def enroll_import(body: ImportEnrollment):
        with runtime.guard:
            face, model_key = runtime.imports.capture(body.import_id, body.capture_token)
            person = runtime.save_face(face, model_key, body.name, body.person_id)
            runtime.imports.consume(body.import_id, body.capture_token)
            return person

    @app.delete("/api/imports/{import_id}", status_code=204)
    def discard_import(import_id: str):
        with runtime.guard:
            runtime.imports.discard(import_id)
        return Response(status_code=204)

    @app.post("/api/captures/pin")
    def pin_capture(body: CapturePin):
        with runtime.guard:
            session = runtime.sessions.get(body.session_id)
            if not session:
                raise HTTPException(409, "La cámara se desconectó")
            session.pin(body.capture_token)
            return {"expires_in_seconds": 60}

    @app.get("/api/events")
    def events(person_id: str | None = None, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)):
        return runtime.store.events(person_id, offset, limit)

    @app.delete("/api/events", status_code=204)
    def clear_events():
        runtime.store.clear_events()
        return Response(status_code=204)

    @app.get("/api/events.csv")
    def export_events(person_id: str | None = None):
        # Snapshot bounded to 100k records; ordinary UI export doesn't expose vectors or photos.
        rows = runtime.store.events(person_id, 0, 100001)
        if rows["total"] > 100000:
            raise HTTPException(400, "Demasiados eventos; filtra por persona o utiliza la copia SQLite")
        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["persona_id", "nombre", "primera_deteccion_UTC", "ultima_deteccion_UTC", "observaciones", "similitud_maxima"])
        for event in rows["items"]:
            name = event["name"]
            if name.lstrip().startswith(("=", "+", "-", "@")) or name.startswith(("\t", "\r", "\n")):
                name = "'" + name
            writer.writerow([event["person_id"], name, event["first_seen"], event["last_seen"],
                             event["observations"], event["best_score"]])
        return Response("\ufeff" + output.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="apariciones.csv"'})

    @app.patch("/api/settings")
    def settings_update(body: Settings):
        with runtime.guard:
            fixed = ("provider", "model_pack", "detector_size", "detection_threshold", "inference_threads")
            if any(getattr(body, key) != getattr(runtime.settings, key) for key in fixed):
                raise HTTPException(409, "Modifica los parámetros del motor en config.local.json y reinicia la aplicación")
            save_settings(body)
            runtime.settings = body
            if runtime.engine:
                runtime.engine.settings = body
            runtime.reload_gallery()
            runtime.store.purge(body.retention_days)
            return body.model_dump()

    @app.websocket("/ws/live")
    async def live(ws: WebSocket):
        if ws.url.hostname not in LOOPBACK or not same_origin(ws.headers.get("origin", ""), ws.headers.get("host", "")):
            await ws.close(code=1008)
            return
        await ws.accept()
        session = Session()
        with runtime.guard:
            accepted = runtime.state == "ready" and len(runtime.sessions) < 4
            if accepted:
                runtime.sessions[session.id] = session
        if not accepted:
            await ws.send_json({"type": "error", "detail": runtime.error or "Motor cargando o máximo de 4 sesiones alcanzado"})
            await ws.close(code=1013)
            return
        try:
            await ws.send_json({"type": "ready", "session_id": session.id})
            while True:
                message = await ws.receive()
                if message["type"] == "websocket.disconnect":
                    break
                raw = message.get("bytes")
                if raw is None:
                    await ws.send_json({"type": "error", "detail": "Se esperaba un fotograma binario JPEG"})
                    continue
                if len(raw) > MAX_FRAME_BYTES:
                    await ws.close(code=1009)
                    break
                remaining = 1 / runtime.settings.analysis_fps - (time.monotonic() - session.last_frame)
                if remaining > 0:
                    await asyncio.sleep(remaining)
                session.last_frame = time.monotonic()
                try:
                    result = await asyncio.to_thread(runtime.process, session, raw)
                    await ws.send_json(result)
                except ValueError as exc:
                    await ws.send_json({"type": "error", "detail": str(exc)})
                except Exception:
                    log.exception("Fallo en la inferencia de una sesión")
                    await ws.send_json({"type": "error", "detail": "Falló el análisis. Revisa la terminal y reinicia la cámara."})
                    break
        except WebSocketDisconnect:
            pass
        finally:
            runtime.close_session(session)

    @app.websocket("/ws/remote")
    async def remote(ws: WebSocket):
        if ws.url.hostname not in LOOPBACK or not same_origin(ws.headers.get("origin", ""), ws.headers.get("host", "")):
            await ws.close(code=1008)
            return
        await ws.accept()
        source = network_source_factory()
        session = Session()
        pending_request = frame_task = None
        try:
            try:
                data = await asyncio.wait_for(ws.receive_json(),timeout=15)
                if not isinstance(data,dict) or set(data) != {"url"} or not isinstance(data["url"],str):
                    raise ValueError("Introduce una URL de cámara o vídeo válida")
                url = validate_source_url(data["url"])
            except asyncio.TimeoutError:
                raise ValueError("No se recibió la URL de la fuente a tiempo") from None
            with runtime.guard:
                if runtime.state != "ready" or len(runtime.sessions) >= 4:
                    raise ValueError(runtime.error or "Motor cargando o máximo de 4 sesiones alcanzado")
                runtime.sessions[session.id] = session
            await source.open(url,runtime.settings)
            await ws.send_json({"type":"ready","session_id":session.id,"source":"remote"})
            pending_request = asyncio.create_task(ws.receive())
            while True:
                message = await pending_request
                pending_request = None
                if message["type"] == "websocket.disconnect":
                    break
                if message.get("text") != "next":
                    raise ValueError("Solicita un fotograma mediante el mensaje next")
                # Receive the next request early so disconnects interrupt stalled sources.
                pending_request = asyncio.create_task(ws.receive())
                frame_task = asyncio.create_task(source.next_frame())
                done, _ = await asyncio.wait({frame_task,pending_request},return_when=asyncio.FIRST_COMPLETED)
                if pending_request in done:
                    message = pending_request.result()
                    if message["type"] != "websocket.disconnect":
                        raise ValueError("Espera el resultado antes de solicitar otro fotograma")
                    break
                raw = frame_task.result()
                frame_task = None
                remaining = 1/runtime.settings.analysis_fps - (time.monotonic()-session.last_frame)
                if remaining > 0:
                    await asyncio.sleep(remaining)
                session.last_frame = time.monotonic()
                result = await asyncio.to_thread(runtime.process,session,raw)
                await ws.send_bytes(raw)
                await ws.send_json(result)
        except WebSocketDisconnect:
            pass
        except (ValueError,asyncio.TimeoutError) as exc:
            detail = str(exc) if isinstance(exc,ValueError) else "La fuente no responde. Comprueba la URL y la conexión."
            try:
                await ws.send_json({"type":"error","detail":detail})
                await ws.close(code=1013)
            except (RuntimeError,WebSocketDisconnect):
                pass
        except Exception:
            # Never log URL-bearing subprocess exceptions or credentials.
            log.error("No se pudo procesar una fuente de vídeo por URL")
            try:
                await ws.send_json({"type":"error","detail":"No se pudo procesar la fuente. Comprueba FFmpeg, la URL y el acceso a la cámara."})
                await ws.close(code=1011)
            except (RuntimeError,WebSocketDisconnect):
                pass
        finally:
            tasks = [t for t in (pending_request, frame_task) if t]
            for task in tasks:
                task.cancel()

            async def cleanup():
                try:
                    await asyncio.gather(*tasks, return_exceptions=True)
                finally:
                    await source.close()

            # Shielded: even if this handler is itself cancelled (server shutdown), the
            # source (an FFmpeg subprocess) is still closed and the session released.
            try:
                await asyncio.shield(asyncio.ensure_future(cleanup()))
            finally:
                runtime.close_session(session)

    @app.get("/")
    def index():
        return FileResponse(ROOT / "face_detector/static/index.html")

    @app.get("/docs", include_in_schema=False)
    def api_reference():
        return FileResponse(ROOT / "face_detector/static/api.html")

    app.mount("/static", StaticFiles(directory=ROOT / "face_detector/static"), name="static")
    return app


app = create_app()
