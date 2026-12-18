"""Network video decoding via FFmpeg; URLs never enter a shell or application logs."""
import asyncio
from contextlib import suppress
import shutil
from urllib.parse import urlsplit
from .vision import MAX_FRAME_BYTES

NETWORK_PROTOCOLS = "http,https,tcp,tls,rtsp,rtsps,rtp,udp,crypto,httpproxy"


def validate_source_url(value):
    url = value.strip()
    if not url or len(url) > 4096 or any(c.isspace() or ord(c) < 32 for c in url):
        raise ValueError("Introduce una URL válida sin espacios; usa %20 si es necesario")
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() not in {"http","https","rtsp","rtsps"} or not parsed.hostname:
            raise ValueError()
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            raise ValueError()
    except ValueError:
        raise ValueError("Utiliza una URL completa RTSP, RTSPS, HTTP o HTTPS de cámara o vídeo") from None
    return url


def ffmpeg_command(url, settings, executable):
    url = validate_source_url(url)
    command = [executable,"-nostdin","-hide_banner","-loglevel","error",
               "-protocol_whitelist",NETWORK_PROTOCOLS,"-rw_timeout","15000000","-threads","2"]
    if urlsplit(url).scheme.lower() in {"rtsp","rtsps"}:
        command += ["-rtsp_transport","tcp","-timeout","15000000"]
    if urlsplit(url).scheme.lower() in {"https","rtsps"}:
        command += ["-tls_verify","1"]
    command += ["-i",url,"-map","0:v:0","-an","-sn","-dn",
                "-vf",f"fps={settings.analysis_fps},scale=w='min({settings.frame_width},iw)':h='min(1080,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setpts=PTS-STARTPTS,realtime",
                "-threads","2","-c:v","mjpeg","-q:v","5","-f","image2pipe","pipe:1"]
    return command


class JpegFramer:
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, chunk):
        self.buffer.extend(chunk)
        frames = []
        while True:
            start = self.buffer.find(b"\xff\xd8")
            if start < 0:
                self.buffer[:] = self.buffer[-1:]
                break
            if start:
                del self.buffer[:start]
            end = self.buffer.find(b"\xff\xd9",2)
            if end < 0:
                if len(self.buffer) > MAX_FRAME_BYTES:
                    raise ValueError("La fuente genera fotogramas demasiado grandes")
                break
            end += 2
            if end > MAX_FRAME_BYTES:
                raise ValueError("La fuente genera fotogramas demasiado grandes")
            frames.append(bytes(self.buffer[:end]))
            del self.buffer[:end]
        return frames


class NetworkSource:
    def __init__(self):
        self.process = None
        self.reader = None
        self.queue = asyncio.Queue(maxsize=1)

    async def open(self, url, settings):
        executable = shutil.which("ffmpeg")
        if not executable:
            raise ValueError("FFmpeg no está instalado. Instálalo para abrir fuentes por URL; las webcams siguen disponibles.")
        command = ffmpeg_command(url,settings,executable)
        self.process = await asyncio.create_subprocess_exec(*command,stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,stdin=asyncio.subprocess.DEVNULL)
        self.reader = asyncio.create_task(self._read())

    def _replace(self, item):
        if self.queue.full():
            self.queue.get_nowait()
        self.queue.put_nowait(item)

    async def _read(self):
        framer = JpegFramer()
        try:
            while chunk := await self.process.stdout.read(65536):
                for frame in framer.feed(chunk):
                    self._replace(frame)
            # Preserve the final frame of finite video sources before signaling EOF.
            await self.queue.put(None)
        except asyncio.CancelledError:
            raise
        except Exception:
            self._replace(None)

    async def next_frame(self):
        frame = await asyncio.wait_for(self.queue.get(),timeout=20)
        if frame is None:
            raise ValueError("La fuente terminó o no se pudo abrir. Comprueba la URL directa del vídeo, sus credenciales y la conexión.")
        return frame

    async def close(self):
        if self.reader:
            self.reader.cancel()
            with suppress(asyncio.CancelledError):
                await self.reader
        if self.process and self.process.returncode is None:
            with suppress(ProcessLookupError):
                self.process.terminate()
            try:
                await asyncio.wait_for(self.process.wait(),timeout=2)
            except asyncio.TimeoutError:
                with suppress(ProcessLookupError):
                    self.process.kill()
                await self.process.wait()
