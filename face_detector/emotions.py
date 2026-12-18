"""Optional, local EmotiEffLib inference. No model downloads during camera use."""
import hashlib
from pathlib import Path
import tempfile
import urllib.request

import numpy as np

MODEL_NAME = "enet_b0_8_best_afew"
MODEL_SHA256 = "7aa2ea31c1311f4f8aa9d3fdb085d418dd4e7a48c4b9ed41df8c044f91d0213f"
MODEL_URL = ("https://raw.githubusercontent.com/sb-ai-lab/EmotiEffLib/"
             "af833487321c3efdcb1768a91a6c656a1986fdf6/models/affectnet_emotions/onnx/"
             f"{MODEL_NAME}.onnx")
LABELS = {"Anger": "Enfado", "Contempt": "Desprecio", "Disgust": "Asco", "Fear": "Miedo",
          "Happiness": "Alegría", "Neutral": "Neutral", "Sadness": "Tristeza", "Surprise": "Sorpresa"}
MIN_CONFIDENCE = 0.45


def model_path(root):
    return Path(root) / "emotiefflib" / f"{MODEL_NAME}.onnx"


def verify_model(path):
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != MODEL_SHA256:
        raise RuntimeError("Modelo de expresiones ausente o dañado. Ejecuta ./instalar.sh.")


def download_model(root):
    """Pinned official ONNX weights, bounded download and atomic installation."""
    path = model_path(root)
    if path.is_file():
        try:
            verify_model(path)
            return path
        except RuntimeError:
            pass  # Replace a damaged copy only after verifying the new download.
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".download", delete=False) as output:
            temporary = Path(output.name)
            request = urllib.request.Request(MODEL_URL, headers={"User-Agent": "FaceRegistry/1.0"})
            with urllib.request.urlopen(request, timeout=45) as response:
                total = 0
                while chunk := response.read(1024 * 1024):
                    total += len(chunk)
                    if total > 25 * 1024 * 1024:
                        raise ValueError("El modelo de expresiones supera el tamaño permitido")
                    output.write(chunk)
        verify_model(temporary)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


def load_recognizer(path, threads):
    # EmotiEffLib 1.1.1 hardcodes ~/.emotiefflib and downloads missing weights.
    # Adapt only its constructor to use a verified project-local file and bounded
    # CPU threads. Preprocessing, feature extraction and classification stay upstream.
    import onnx
    import onnxruntime as ort
    from onnx import TensorProto, helper, numpy_helper
    from emotiefflib.facial_analysis import EmotiEffLibRecognizerBase, EmotiEffLibRecognizerOnnx

    class LocalRecognizer(EmotiEffLibRecognizerOnnx):
        def __init__(self):
            EmotiEffLibRecognizerBase.__init__(self, MODEL_NAME)
            model = onnx.load(str(path), load_external_data=False)
            graph = model.graph
            node = graph.node[-1]
            if node.op_type != "Gemm" or len(node.input) != 3:
                raise RuntimeError("Clasificador ONNX de expresiones incompatible")
            tensors = {t.name: t for t in graph.initializer}
            self.classifier_weights = numpy_helper.to_array(tensors[node.input[1]])
            self.classifier_bias = numpy_helper.to_array(tensors[node.input[2]])
            graph.node.remove(node)
            graph.output.remove(graph.output[0])
            graph.output.append(helper.make_tensor_value_info(
                node.input[0], TensorProto.FLOAT, [None, self.classifier_weights.shape[1]]))
            options = ort.SessionOptions()
            options.intra_op_num_threads = min(threads, 4)
            options.inter_op_num_threads = 1
            options.log_severity_level = 3
            ort.disable_telemetry_events()
            self.ort_session = ort.InferenceSession(model.SerializeToString(), options,
                                                    providers=["CPUExecutionProvider"])

    return LocalRecognizer()


class EmotionAnalyzer:
    """Called only under Runtime.guard, including load, predict and release."""
    def __init__(self, root, threads):
        self.path = model_path(root)
        self.threads = threads
        self.recognizer = None

    def load(self):
        if self.recognizer is not None:
            return
        verify_model(self.path)
        recognizer = load_recognizer(self.path, self.threads)
        recognizer.predict_emotions(np.zeros((224, 224, 3), dtype=np.uint8), logits=False)
        self.recognizer = recognizer

    def close(self):
        self.recognizer = None

    def analyze(self, image, observations):
        if self.recognizer is None:
            raise RuntimeError("Modelo de expresiones no cargado")
        result = [None] * len(observations)
        for index, face in enumerate(observations):
            # Use the current RGB frame and its exact detection, never another track's crop.
            box = np.asarray(face.box, dtype=float)
            if box.shape != (4,) or not np.isfinite(box).all() or not face.usable:
                continue
            x1, y1, x2, y2 = box
            bounds = (max(0, int(x1)), max(0, int(y1)), min(image.width, int(x2)), min(image.height, int(y2)))
            if min(bounds[2] - bounds[0], bounds[3] - bounds[1]) < 32:
                continue
            crop = np.asarray(image.crop(bounds).convert("RGB"))
            # One face at a time bounds peak memory even at max_faces=50.
            labels, scores = self.recognizer.predict_emotions(crop, logits=False)
            scores = np.asarray(scores)
            if scores.shape != (1, 8) or not np.isfinite(scores).all() or labels[0] not in LABELS:
                raise RuntimeError("Salida de expresiones inválida")
            confidence = float(np.max(scores[0]))
            if not 0 <= confidence <= 1:
                raise RuntimeError("Puntuación de expresiones inválida")
            result[index] = {"label": LABELS[labels[0]] if confidence >= MIN_CONFIDENCE else "Incierta",
                             "confidence": round(confidence, 4)}
        return result
