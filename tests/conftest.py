import io
import asyncio
import time
import numpy as np
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from face_detector.config import Settings
from face_detector.db import Store
from face_detector.main import create_app
from face_detector.vision import Observation


def polling_loop():
    # Some restricted containers block writes to asyncio's wakeup socket.
    # A periodic callback keeps the *test client's* loop responsive to posted
    # cross-thread work, without changing application code or mocking its IO.
    loop = asyncio.new_event_loop()
    def tick():
        loop.call_later(.01, tick)
    loop.call_later(.01, tick)
    return loop


def jpeg(color="gray", size=(640, 480)):
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, "JPEG")
    return output.getvalue()


def vector(index=0):
    result = np.zeros(512, dtype=np.float32)
    result[index] = 1
    return result


def face(index=0, box=None, usable=True):
    return Observation(np.array(box if box is not None else [40, 40, 180, 200], dtype=np.float32),
                       vector(index), jpeg(size=(112, 112)), .99, 120, usable,
                       "" if usable else "Cara desenfocada")


class FakeEngine:
    """Deterministic test double. Never available from the production application."""
    def __init__(self, settings, root):
        self.settings = settings
        self.provider = "TEST"
        self.warning = ""
        self.model_key = "test:model-v1"
        self.observations = [face()]

    def detect(self, image):
        return self.observations


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "registry.sqlite3")


@pytest.fixture
def client(store, tmp_path, monkeypatch):
    monkeypatch.setenv("FACE_CONFIG", str(tmp_path / "config.local.json"))
    app = create_app(Settings(), store, FakeEngine)
    with TestClient(app, base_url="http://localhost", backend_options={"loop_factory": polling_loop}) as client:
        for _ in range(100):
            if app.state.runtime.state != "loading":
                break
            time.sleep(.005)
        assert app.state.runtime.state == "ready"
        yield client


@pytest.fixture
def network_stub(monkeypatch):
    from face_detector.sources import NetworkSource
    instances = []
    async def open(self, url, settings):
        self.test_url = url
        self.test_closed = False
        instances.append(self)
    async def next_frame(self):
        await asyncio.sleep(.005)
        return jpeg()
    async def close(self):
        self.test_closed = True
    monkeypatch.setattr(NetworkSource, "open", open)
    monkeypatch.setattr(NetworkSource, "next_frame", next_frame)
    monkeypatch.setattr(NetworkSource, "close", close)
    return instances
