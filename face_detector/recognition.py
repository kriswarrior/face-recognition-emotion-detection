from collections import OrderedDict
from dataclasses import dataclass
import base64
import secrets
import time
import numpy as np
from .vision import normalize


class Gallery:
    def __init__(self, store, model_key):
        self.people = {p["id"]: p for p in store.people()}
        rows = store.gallery(model_key)
        self.ids = [r[0] for r in rows]
        self.matrix = np.stack([normalize(r[1]) for r in rows]) if rows else None

    def match(self, vector, threshold, margin):
        if self.matrix is None:
            return None, 0.0, "Sin personas registradas con este modelo"
        scores = self.matrix @ normalize(vector)
        best = {}
        for pid, score in zip(self.ids, scores):
            best[pid] = max(best.get(pid, -1.0), float(score))
        ranked = sorted(best.items(), key=lambda item: item[1], reverse=True)
        pid, score = ranked[0]
        if score < threshold:
            return None, score, "Sin coincidencia suficiente"
        if len(ranked) > 1 and score - ranked[1][1] < margin:
            return None, score, "Coincidencia ambigua"
        return pid, score, ""


def iou(a, b):
    size = np.maximum(0, np.minimum(a[2:], b[2:]) - np.maximum(a[:2], b[:2]))
    intersection = np.prod(size)
    area = np.prod(np.maximum(0, a[2:] - a[:2])) + np.prod(np.maximum(0, b[2:] - b[:2]))
    return float(intersection / max(area - intersection, 1e-8))


@dataclass
class Track:
    number: int
    box: np.ndarray
    embedding: np.ndarray
    last_seen: float
    candidate: str | None = None
    streak: int = 0


class Session:
    def __init__(self):
        self.id = secrets.token_urlsafe(24)
        self.tracks = {}
        self.sequence = 0
        self.captures = OrderedDict()
        self.pinned = OrderedDict()
        self.last_frame = 0.0
        self.last_purge = time.monotonic()
        self.emotions_enabled = False
        self.emotions_revision = 0
        self.emotions_error = ""

    def reset_confirmation(self):
        for track in self.tracks.values():
            track.candidate, track.streak = None, 0

    def process(self, observations, gallery, settings, store, model_key, now=None):
        now = time.monotonic() if now is None else now
        self.tracks = {k: t for k, t in self.tracks.items() if now - t.last_seen <= settings.track_ttl_seconds}
        self.captures = OrderedDict((k, v) for k, v in self.captures.items() if now - v[0] < 60)
        # Appearance plus geometry, with one-to-one assignment in each frame.
        pairs = []
        for index, face in enumerate(observations):
            for key, track in self.tracks.items():
                appearance = float(face.embedding @ track.embedding)
                overlap = iou(face.box, track.box)
                if appearance >= 0.35 and (overlap >= 0.05 or appearance >= 0.65):
                    pairs.append((0.7 * appearance + 0.3 * overlap, index, key))
        assigned, used = {}, set()
        for _, index, key in sorted(pairs, reverse=True):
            if index not in assigned and key not in used:
                assigned[index] = key
                used.add(key)
        matches = [gallery.match(f.embedding, settings.similarity_threshold, settings.ambiguity_margin)
                   if f.usable else (None, 0.0, f.reason) for f in observations]
        # One registered identity cannot label two separate faces in a frame.
        winners = {}
        for index, (pid, score, _) in enumerate(matches):
            if pid and (pid not in winners or score > matches[winners[pid]][1]):
                winners[pid] = index
        result = []
        visible = set()
        for index, face in enumerate(observations):
            key = assigned.get(index)
            if key is None:
                self.sequence += 1
                key = self.sequence
                self.tracks[key] = Track(key, face.box, face.embedding, now)
            track = self.tracks[key]
            visible.add(key)
            track.box, track.embedding, track.last_seen = face.box, face.embedding, now
            pid, score, reason = matches[index]
            if pid and winners[pid] != index:
                pid, reason = None, "Identidad repetida: coincidencia sin confirmar"
            track.streak = track.streak + 1 if pid and track.candidate == pid else (1 if pid else 0)
            track.candidate = pid
            confirmed = pid if pid and track.streak >= settings.confirmation_frames else None
            person = gallery.people.get(confirmed) if confirmed else None
            if confirmed:
                store.record(confirmed, self.id, score, settings.event_gap_seconds)
            token = secrets.token_urlsafe(18)
            self.captures[token] = (now, face, model_key)
            while len(self.captures) > 200:
                self.captures.popitem(last=False)
            label = (person["name"] or confirmed) if person else f"T-{key:04d}"
            result.append({"track_id": f"T-{key:04d}", "person_id": confirmed, "label": label,
                           "box": [round(float(n), 2) for n in face.box], "similarity": round(score, 4),
                           "detection_score": round(face.score, 4), "sharpness": round(face.sharpness, 1),
                           "usable": face.usable, "reason": reason or ("Confirmando coincidencia" if pid and not confirmed else ""),
                           "confirmed": bool(confirmed), "capture_token": token,
                           "thumbnail": "data:image/jpeg;base64," + base64.b64encode(face.image).decode()})
        # Missing observations break consecutive-frame confirmation.
        for key, track in self.tracks.items():
            if key not in visible:
                track.candidate, track.streak = None, 0
        if now - self.last_purge > 3600:
            store.purge(settings.retention_days)
            self.last_purge = now
        return result

    def capture(self, token):
        entry = self.pinned.get(token) or self.captures.get(token)
        if entry is None or time.monotonic() - entry[0] >= 60:
            raise ValueError("La captura caducó. Selecciona de nuevo la cara en el vídeo.")
        return entry[1:]

    def pin(self, token):
        self.capture(token)
        self.pinned = OrderedDict((k, v) for k, v in self.pinned.items() if time.monotonic() - v[0] < 60)
        self.pinned[token] = self.captures.get(token) or self.pinned[token]
        while len(self.pinned) > 8:
            self.pinned.popitem(last=False)
