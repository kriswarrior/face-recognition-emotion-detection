from types import SimpleNamespace
from io import BytesIO
import hashlib
import numpy as np
import pytest
from PIL import Image

from conftest import face, jpeg
from face_detector import emotions
from face_detector.emotions import EmotionAnalyzer

HEADERS = {"X-Local-App": "1"}
WS_HEADERS = {"origin": "http://localhost"}


class StubRecognizer:
    def __init__(self):
        self.crops = []

    def predict_emotions(self, crop, logits=True):
        assert logits is False
        self.crops.append(crop.copy())
        # Distinct classes for red and blue faces to catch swapped boxes/RGB.
        red = crop[0, 0, 0] > crop[0, 0, 2]
        scores = np.zeros((1, 8))
        scores[0, 4 if red else 6] = .9
        return ["Happiness" if red else "Sadness"], scores


@pytest.fixture
def analyzer_stub(client, monkeypatch):
    analyzer = client.app.state.runtime.emotions
    counts = {"loads": 0}

    def load():
        if analyzer.recognizer is None:
            counts["loads"] += 1
            analyzer.recognizer = StubRecognizer()

    monkeypatch.setattr(analyzer, "load", load)
    return analyzer, counts


def toggle(client, sid, enabled):
    return client.patch(f"/api/sessions/{sid}/emotions", headers=HEADERS, json={"enabled": enabled})


def frame(ws):
    ws.send_bytes(jpeg("red"))
    result = ws.receive_json()
    assert result["type"] == "frame"
    return result


def test_lazy_activation_is_session_scoped_and_released(client, analyzer_stub):
    analyzer, counts = analyzer_stub
    with client.websocket_connect("ws://localhost/ws/live", headers=WS_HEADERS) as a:
        sid = a.receive_json()["session_id"]
        assert frame(a)["faces"][0]["emotion"] is None
        assert counts["loads"] == 0
        enabled = toggle(client, sid, True).json()
        result = frame(a)
        assert result["emotions"]["revision"] == enabled["revision"]
        assert result["faces"][0]["emotion"]["label"] == "Alegría"
        with client.websocket_connect("ws://localhost/ws/live", headers=WS_HEADERS) as b:
            other = b.receive_json()["session_id"]
            assert frame(b)["faces"][0]["emotion"] is None
            assert toggle(client, other, True).status_code == 200
            assert counts["loads"] == 1
            assert toggle(client, sid, False).status_code == 200
            assert frame(a)["faces"][0]["emotion"] is None
            assert analyzer.recognizer is not None  # Other tab still owns the model.
        assert analyzer.recognizer is None
        assert toggle(client, sid, True).status_code == 200
        assert counts["loads"] == 2
    assert analyzer.recognizer is None
    assert toggle(client, sid, True).status_code == 409


def test_load_failure_preserves_camera(client, monkeypatch):
    def broken():
        raise RuntimeError("missing weights")
    monkeypatch.setattr(client.app.state.runtime.emotions, "load", broken)
    with client.websocket_connect("ws://localhost/ws/live", headers=WS_HEADERS) as ws:
        sid = ws.receive_json()["session_id"]
        assert toggle(client, sid, True).status_code == 503
        result = frame(ws)
        assert len(result["faces"]) == 1 and result["emotions"]["enabled"] is False


def test_inference_failure_disables_and_can_retry(client, analyzer_stub, monkeypatch):
    analyzer, _ = analyzer_stub
    with client.websocket_connect("ws://localhost/ws/live", headers=WS_HEADERS) as ws:
        sid = ws.receive_json()["session_id"]
        toggle(client, sid, True)
        with monkeypatch.context() as patch:
            def broken(*args):
                raise RuntimeError("bad inference")
            patch.setattr(analyzer, "analyze", broken)
            result = frame(ws)
        assert result["faces"][0]["emotion"] is None
        assert result["emotions"]["enabled"] is False and result["emotions"]["error"]
        assert analyzer.recognizer is None
        assert toggle(client, sid, True).status_code == 200
        assert frame(ws)["faces"][0]["emotion"]["label"] == "Alegría"


def test_toggle_security_and_strict_validation(client, analyzer_stub):
    with client.websocket_connect("ws://localhost/ws/live", headers=WS_HEADERS) as ws:
        sid = ws.receive_json()["session_id"]
        path = f"/api/sessions/{sid}/emotions"
        assert client.patch(path, json={"enabled": True}).status_code == 403
        assert client.patch(path, headers={**HEADERS, "origin": "https://evil.test"}, json={"enabled": True}).status_code == 403
        assert client.patch(path, headers=HEADERS, json={"enabled": "false"}).status_code == 422
        assert client.patch(path, headers=HEADERS, json={"enabled": True, "model": "other"}).status_code == 422


def test_remote_uses_same_optional_analysis(client, network_stub, analyzer_stub):
    analyzer, _ = analyzer_stub
    with client.websocket_connect("ws://localhost/ws/remote", headers=WS_HEADERS) as ws:
        ws.send_json({"url": "http://camera.test/live"})
        sid = ws.receive_json()["session_id"]
        assert toggle(client, sid, True).status_code == 200
        ws.send_text("next")
        ws.receive_bytes()
        result = ws.receive_json()
        assert result["emotions"]["enabled"] and result["faces"][0]["emotion"]
    assert analyzer.recognizer is None


def test_rgb_crops_match_each_detection_and_skip_bad_faces(tmp_path):
    analyzer = EmotionAnalyzer(tmp_path, 2)
    analyzer.recognizer = StubRecognizer()
    image = Image.new("RGB", (200, 100), "red")
    image.paste("blue", (100, 0, 200, 100))
    observations = [face(box=[0, 0, 100, 100]), face(1, [100, 0, 200, 100]),
                    face(2, [0, 0, 20, 20]), face(3, usable=False)]
    result = analyzer.analyze(image, observations)
    assert [r["label"] if r else None for r in result] == ["Alegría", "Tristeza", None, None]
    assert len(analyzer.recognizer.crops) == 2
    assert analyzer.analyze(image, []) == []


def test_uncertain_and_invalid_predictions(tmp_path):
    analyzer = EmotionAnalyzer(tmp_path, 2)
    analyzer.recognizer = SimpleNamespace(predict_emotions=lambda *a, **kw: (["Neutral"], np.full((1, 8), .125)))
    assert analyzer.analyze(Image.new("RGB", (640, 480)), [face()])[0]["label"] == "Incierta"
    analyzer.recognizer.predict_emotions = lambda *a, **kw: (["Neutral"], np.full((1, 8), np.nan))
    with pytest.raises(RuntimeError, match="inválida"):
        analyzer.analyze(Image.new("RGB", (640, 480)), [face()])


def test_load_verifies_weights_before_import_and_never_downloads(tmp_path, monkeypatch):
    analyzer = EmotionAnalyzer(tmp_path, 2)
    monkeypatch.setattr(emotions, "load_recognizer", lambda *a: pytest.fail("Unverified model loaded"))
    monkeypatch.setattr(emotions.urllib.request, "urlopen", lambda *a, **kw: pytest.fail("Runtime download"))
    with pytest.raises(RuntimeError, match="ausente o dañado"):
        analyzer.load()
    analyzer.path.parent.mkdir()
    analyzer.path.write_bytes(b"corrupt weights")
    with pytest.raises(RuntimeError, match="ausente o dañado"):
        analyzer.load()
    assert analyzer.recognizer is None


def test_downloader_verifies_before_replacing_and_repairs(tmp_path, monkeypatch):
    expected = b"verified model content"
    monkeypatch.setattr(emotions, "MODEL_SHA256", hashlib.sha256(expected).hexdigest())
    path = emotions.model_path(tmp_path)
    path.parent.mkdir()
    path.write_bytes(b"old damaged copy")
    monkeypatch.setattr(emotions.urllib.request, "urlopen", lambda *a, **kw: BytesIO(b"invalid download"))
    with pytest.raises(RuntimeError, match="ausente o dañado"):
        emotions.download_model(tmp_path)
    assert path.read_bytes() == b"old damaged copy"
    assert not list(path.parent.glob("*.download"))
    monkeypatch.setattr(emotions.urllib.request, "urlopen", lambda *a, **kw: BytesIO(expected))
    assert emotions.download_model(tmp_path) == path
    assert path.read_bytes() == expected
    monkeypatch.setattr(emotions.urllib.request, "urlopen", lambda *a, **kw: pytest.fail("Unexpected download"))
    assert emotions.download_model(tmp_path) == path
