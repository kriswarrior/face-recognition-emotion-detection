"""Bounded, temporary staging of photo detections before manual enrollment.

Access is serialized by Runtime.guard. No original photograph is retained.
"""
from dataclasses import dataclass
import base64
import secrets
import time

IMPORT_TTL_SECONDS = 30 * 60
MAX_PENDING_FACES = 500


@dataclass
class ImportBatch:
    created_at: float
    model_key: str
    faces: dict


class ImportQueue:
    def __init__(self):
        self.batches = {}

    def prune(self):
        cutoff = time.monotonic() - IMPORT_TTL_SECONDS
        self.batches = {key: batch for key, batch in self.batches.items() if batch.created_at > cutoff}

    @property
    def count(self):
        return sum(len(batch.faces) for batch in self.batches.values())

    def stage(self, observations, model_key, gallery, settings):
        self.prune()
        if self.count + len(observations) > MAX_PENDING_FACES:
            raise OverflowError("Hay demasiadas caras pendientes. Guarda o descarta imágenes antes de importar más.")
        if not observations:
            return {"import_id": None, "faces": [], "expires_in_seconds": IMPORT_TTL_SECONDS}
        import_id = secrets.token_urlsafe(24)
        captures, result = {}, []
        for index, face in enumerate(observations, start=1):
            token = secrets.token_urlsafe(24)
            captures[token] = face
            pid, similarity, _ = gallery.match(face.embedding, settings.similarity_threshold,
                                               settings.ambiguity_margin) if face.usable else (None, 0.0, "")
            person = gallery.people.get(pid)
            reason = face.reason
            if reason == "Acércate a la cámara":
                reason = "La cara es demasiado pequeña; utiliza una imagen más cercana"
            result.append({"capture_token": token, "face_number": index,
                           "box": [round(float(n), 2) for n in face.box],
                           "thumbnail": "data:image/jpeg;base64," + base64.b64encode(face.image).decode(),
                           "usable": face.usable, "reason": reason, "sharpness": round(face.sharpness, 1),
                           "detection_score": round(face.score, 4), "suggested_person_id": pid,
                           "suggested_name": person["name"] if person else "",
                           "similarity": round(similarity, 4)})
        self.batches[import_id] = ImportBatch(time.monotonic(), model_key, captures)
        return {"import_id": import_id, "faces": result, "expires_in_seconds": IMPORT_TTL_SECONDS}

    def capture(self, import_id, token):
        self.prune()
        batch = self.batches.get(import_id)
        if batch is None or token not in batch.faces:
            raise ValueError("La cara importada caducó o ya se guardó. Vuelve a procesar la imagen.")
        return batch.faces[token], batch.model_key

    def consume(self, import_id, token):
        batch = self.batches[import_id]
        batch.faces.pop(token)
        if not batch.faces:
            del self.batches[import_id]

    def discard(self, import_id):
        self.prune()
        self.batches.pop(import_id, None)
