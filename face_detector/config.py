from pathlib import Path
import json
import os
from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_pack: str = Field(default="buffalo_l", pattern="^(buffalo_l|antelopev2)$")
    provider: str = Field(default="auto", pattern="^(auto|cpu|cuda)$")
    detector_size: int = Field(default=640, ge=320, le=1280, multiple_of=32)
    detection_threshold: float = Field(default=0.65, ge=0.1, le=0.99)
    similarity_threshold: float = Field(default=0.48, ge=0.1, le=0.95)
    ambiguity_margin: float = Field(default=0.08, ge=0, le=0.5)
    confirmation_frames: int = Field(default=3, ge=1, le=20)
    min_face_size: int = Field(default=60, ge=20, le=400)
    min_sharpness: float = Field(default=25.0, ge=0, le=1000)
    max_faces: int = Field(default=20, ge=1, le=50)
    analysis_fps: int = Field(default=8, ge=1, le=30)
    frame_width: int = Field(default=1280, ge=320, le=1920)
    track_ttl_seconds: float = Field(default=1.5, ge=0.2, le=10)
    event_gap_seconds: int = Field(default=10, ge=2, le=3600)
    retention_days: int = Field(default=90, ge=1, le=3650)
    max_samples_per_person: int = Field(default=30, ge=1, le=100)
    inference_threads: int = Field(default=6, ge=1, le=24)

    @model_validator(mode="after")
    def validate_matching(self):
        if self.similarity_threshold + self.ambiguity_margin > 1:
            raise ValueError("El umbral más el margen no puede superar 1")
        return self


def load_settings(path=None):
    path = Path(path or os.environ.get("FACE_CONFIG", ROOT / "config.local.json"))
    return Settings(**json.loads(path.read_text())) if path.exists() else Settings()


def data_dir():
    return Path(os.environ.get("FACE_DATA_DIR", ROOT / "data")).resolve()


def model_dir():
    return Path(os.environ.get("FACE_MODELS_DIR", ROOT / "models")).resolve()


def save_settings(settings, path=None):
    path = Path(path or os.environ.get("FACE_CONFIG", ROOT / "config.local.json"))
    temp = path.with_suffix(".tmp")
    temp.write_text(settings.model_dump_json(indent=2) + "\n")
    temp.replace(path)
