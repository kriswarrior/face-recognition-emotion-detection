"""SCRFD + ArcFace ONNX. Explicit RGB preprocessing and five-point alignment.

Model architecture/reference: deepinsight/insightface (MIT library).
Pretrained weights: non-commercial research only; downloaded separately.
"""
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import hashlib
import warnings
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_FRAME_BYTES = 1_500_000
MAX_PIXELS = 1920 * 1080
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_UPLOAD_PIXELS = 50_000_000
MAX_UPLOAD_EDGE = 4096
CANONICAL = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                      [41.5493, 92.3655], [70.7299, 92.2041]], dtype=np.float64)
FILES = {"buffalo_l": ("det_10g.onnx", "w600k_r50.onnx"),
         "antelopev2": ("scrfd_10g_bnkps.onnx", "glintr100.onnx")}


@dataclass
class Observation:
    box: np.ndarray
    embedding: np.ndarray
    image: bytes
    score: float
    sharpness: float
    usable: bool
    reason: str


def normalize(vector):
    v = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = np.linalg.norm(v)
    if not np.isfinite(v).all() or not np.isfinite(norm) or norm < 1e-8:
        raise ValueError("Vector facial inválido")
    return v / norm


def decode_image(raw):
    if not raw or len(raw) > MAX_FRAME_BYTES:
        raise ValueError("Fotograma vacío o superior a 1,5 MB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw), formats=["JPEG", "PNG"]) as image:
                if image.format not in ("JPEG", "PNG"):
                    raise ValueError("Utiliza imágenes JPEG o PNG")
                if image.width < 32 or image.height < 32 or image.width * image.height > MAX_PIXELS:
                    raise ValueError("Resolución no válida; máximo 1920×1080 píxeles totales")
                return image.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("No se pudo leer el fotograma") from exc


def decode_upload(raw):
    """Decode a photograph independently of the stricter webcam frame limits."""
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Imagen vacía o superior a 20 MiB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as source:
                if source.format not in ("JPEG", "PNG", "WEBP"):
                    raise ValueError("Formato no compatible. Utiliza JPG, PNG o WebP.")
                if min(source.size) < 32 or source.width * source.height > MAX_UPLOAD_PIXELS:
                    raise ValueError("La imagen debe tener al menos 32 px por lado y como máximo 50 megapíxeles")
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((MAX_UPLOAD_EDGE, MAX_UPLOAD_EDGE), Image.Resampling.LANCZOS)
                image.info.clear()
                return image
    except UnidentifiedImageError as exc:
        # Only JPEG/PNG/WebP decoders are tried (formats=...), so other formats land here.
        raise ValueError("Formato no compatible o archivo dañado. Utiliza JPG, PNG o WebP.") from exc
    except (OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("No se pudo leer la imagen; comprueba que el archivo no esté dañado") from exc


def align_face(image, landmarks):
    source = np.asarray(landmarks, dtype=np.float64)
    # Least-squares similarity transform: x'=a*x-b*y+tx, y'=b*x+a*y+ty.
    design = np.zeros((10, 4), dtype=np.float64)
    design[::2, 0] = source[:, 0]
    design[::2, 1] = -source[:, 1]
    design[::2, 2] = 1
    design[1::2, 0] = source[:, 1]
    design[1::2, 1] = source[:, 0]
    design[1::2, 3] = 1
    a, b, tx, ty = np.linalg.lstsq(design, CANONICAL.reshape(-1), rcond=None)[0]
    matrix = np.array([[a, -b, tx], [b, a, ty], [0, 0, 1]])
    if abs(np.linalg.det(matrix)) < 1e-8:
        raise ValueError("Puntos faciales degenerados")
    inverse = np.linalg.inv(matrix)[:2].reshape(-1)
    return image.transform((112, 112), Image.Transform.AFFINE, inverse, resample=Image.Resampling.BILINEAR)


def nms(boxes, scores, threshold=0.4):
    order = np.argsort(scores)[::-1]
    kept = []
    while order.size:
        i = order[0]
        kept.append(int(i))
        rest = order[1:]
        if not rest.size:
            break
        inter = np.maximum(0, np.minimum(boxes[i, 2:], boxes[rest, 2:]) - np.maximum(boxes[i, :2], boxes[rest, :2]))
        intersection = inter[:, 0] * inter[:, 1]
        areas = np.maximum(0, boxes[:, 2] - boxes[:, 0]) * np.maximum(0, boxes[:, 3] - boxes[:, 1])
        iou = intersection / np.maximum(areas[i] + areas[rest] - intersection, 1e-8)
        order = rest[iou <= threshold]
    return kept


def sharpness(image):
    gray = np.asarray(image.convert("L"), dtype=np.float32)
    if min(gray.shape) < 3:
        return 0.0
    lap = gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:] - 4 * gray[1:-1, 1:-1]
    return float(lap.var())


class Engine:
    def __init__(self, settings, root):
        import onnxruntime as ort
        ort.disable_telemetry_events()
        self.settings = settings
        paths = [Path(root) / settings.model_pack / name for name in FILES[settings.model_pack]]
        if any(not p.is_file() for p in paths):
            raise RuntimeError("Faltan los modelos. Ejecuta ./instalar.sh en tu terminal con acceso a Internet.")
        digest = hashlib.sha256()
        for path in paths:
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
        self.model_key = f"{settings.model_pack}:{digest.hexdigest()}:rgb-align-v1"
        options = ort.SessionOptions()
        options.intra_op_num_threads = settings.inference_threads
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        available = ort.get_available_providers()
        if "CUDAExecutionProvider" in available and hasattr(ort, "preload_dlls"):
            ort.preload_dlls()
        wants_cuda = settings.provider != "cpu" and "CUDAExecutionProvider" in available
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] if wants_cuda else ["CPUExecutionProvider"]
        self.detector = ort.InferenceSession(str(paths[0]), options, providers=providers)
        self.recognizer = ort.InferenceSession(str(paths[1]), options, providers=providers)
        cuda = all("CUDAExecutionProvider" in session.get_providers() for session in (self.detector, self.recognizer))
        if settings.provider == "cuda" and not cuda:
            raise RuntimeError("CUDA fue solicitado pero no está operativo. Ejecuta ./activar_gpu.sh o usa provider=auto/cpu.")
        self.provider = "CUDA" if cuda else "CPU"
        self.warning = "Usando CPU. Puedes activar CUDA con ./activar_gpu.sh." if self.provider == "CPU" else ""
        self.det_input = self.detector.get_inputs()[0].name
        self.rec_input = self.recognizer.get_inputs()[0].name
        if len(self.detector.get_outputs()) != 9:
            raise RuntimeError("Se esperaba un detector SCRFD con 9 salidas y 5 puntos faciales")
        size = settings.detector_size
        self.detector.run(None, {self.det_input: np.zeros((1, 3, size, size), np.float32)})
        self.recognizer.run(None, {self.rec_input: np.zeros((1, 3, 112, 112), np.float32)})

    def detect(self, image):
        size = self.settings.detector_size
        scale = min(size / image.width, size / image.height)
        width, height = max(1, int(image.width * scale)), max(1, int(image.height * scale))
        canvas = Image.new("RGB", (size, size))
        canvas.paste(image.resize((width, height), Image.Resampling.BILINEAR), (0, 0))
        blob = ((np.asarray(canvas, np.float32) - 127.5) / 128.0).transpose(2, 0, 1)[None]
        outputs = self.detector.run(None, {self.det_input: blob})
        boxes, points, scores = [], [], []
        for level, stride in enumerate((8, 16, 32)):
            score = outputs[level].reshape(-1)
            distance = outputs[level + 3].reshape(-1, 4) * stride
            keypoints = outputs[level + 6].reshape(-1, 5, 2) * stride
            ys, xs = np.mgrid[:size // stride, :size // stride]
            centers = np.repeat(np.stack((xs, ys), axis=-1).reshape(-1, 2), 2, axis=0) * stride
            selected = np.where(score >= self.settings.detection_threshold)[0]
            center, dist = centers[selected], distance[selected]
            boxes.append(np.concatenate((center - dist[:, :2], center + dist[:, 2:]), axis=1))
            points.append(center[:, None, :] + keypoints[selected])
            scores.append(score[selected])
        boxes, points, scores = np.concatenate(boxes), np.concatenate(points), np.concatenate(scores)
        result = []
        for i in nms(boxes, scores)[:self.settings.max_faces]:
            box = boxes[i] / scale
            box[[0, 2]] = np.clip(box[[0, 2]], 0, image.width)
            box[[1, 3]] = np.clip(box[[1, 3]], 0, image.height)
            if np.min(box[2:] - box[:2]) < 5:
                continue
            aligned = align_face(image, points[i] / scale)
            pixels = np.asarray(aligned, dtype=np.float32)
            tensor = ((pixels - 127.5) / 127.5).transpose(2, 0, 1)[None]
            embedding = normalize(self.recognizer.run(None, {self.rec_input: tensor})[0])
            crop = image.crop(tuple(int(v) for v in box))
            quality = sharpness(crop.resize((112, 112)))
            reason = ""
            if min(box[2:] - box[:2]) < self.settings.min_face_size:
                reason = "Acércate a la cámara"
            elif quality < self.settings.min_sharpness:
                reason = "Mejora el enfoque o la iluminación"
            crop.thumbnail((224, 224))
            output = BytesIO()
            crop.save(output, format="JPEG", quality=88)
            result.append(Observation(box, embedding, output.getvalue(), float(scores[i]), quality, not reason, reason))
        return result
