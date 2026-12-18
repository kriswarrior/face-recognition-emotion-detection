import asyncio
from contextlib import suppress
import shutil
import subprocess
import time
import numpy as np
import pytest
from PIL import Image
from face_detector.config import Settings
from face_detector.sources import validate_source_url, ffmpeg_command, JpegFramer, NetworkSource
from face_detector.vision import MAX_FRAME_BYTES, decode_image
from conftest import jpeg


@pytest.mark.parametrize("url",["rtsp://192.168.1.20/live","rtsps://cam.test/live","https://host.test/live.m3u8","http://127.0.0.1:8080/video"])
def test_network_url_formats(url):
    assert validate_source_url(url)==url


@pytest.mark.parametrize("url",["file:///etc/passwd","concat:http://a|file:/etc/passwd","ftp://cam/video","http://","http://host:99999/video","https://host/a b","http://host/\nsecret","not a url"])
def test_invalid_sources_rejected(url):
    with pytest.raises(ValueError):validate_source_url(url)


def test_ffmpeg_command_is_not_a_shell_and_restricts_protocols():
    url="rtsp://user:p%40ss@camera.test/live?param=$(touch%20/tmp/nope)"
    command=ffmpeg_command(url,Settings(),"/usr/bin/ffmpeg")
    assert command[command.index("-i")+1]==url
    assert command[command.index("-rtsp_transport")+1]=="tcp"
    protocols=command[command.index("-protocol_whitelist")+1].split(",")
    assert "file" not in protocols and "concat" not in protocols and "pipe" not in protocols
    assert "-rtsp_transport" not in ffmpeg_command("http://camera.test/video",Settings(),"ffmpeg")


def test_jpeg_chunk_framing_and_buffer_limit():
    one,two=jpeg("red"),jpeg("blue")
    framer=JpegFramer()
    assert framer.feed(b"junk"+one[:17])==[]
    assert framer.feed(one[17:]+two[:15])==[one]
    assert framer.feed(two[15:])==[two]
    assert not framer.buffer
    with pytest.raises(ValueError):framer.feed(b"\xff\xd8"+b"x"*MAX_FRAME_BYTES)


def test_ffmpeg_real_synthetic_video_encoding():
    executable=shutil.which("ffmpeg")
    if not executable:pytest.skip("FFmpeg no instalado")
    # No network or private camera: validate our actual scaling and JPEG encoding.
    output_command=ffmpeg_command("http://example.test/video",Settings(),executable)
    command=[executable,"-hide_banner","-loglevel","error","-f","lavfi","-i","testsrc=size=320x240:rate=8"]
    command+=output_command[output_command.index("-map"):]
    command[command.index("pipe:1"):command.index("pipe:1")]=["-frames:v","2"]
    result=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20)
    assert result.returncode==0,result.stderr.decode()
    frames=JpegFramer().feed(result.stdout)
    assert len(frames)==2
    assert decode_image(frames[0]).size==(320,240)


def test_network_websocket_preview_recognition_and_cleanup(client,network_stub):
    headers={"origin":"http://localhost"}
    with client.websocket_connect("ws://localhost/ws/remote",headers=headers) as ws:
        ws.send_json({"url":"rtsp://camera.test/live"})
        ready=ws.receive_json()
        assert ready["type"]=="ready" and ready["source"]=="remote"
        for _ in range(3):
            ws.send_text("next")
            assert ws.receive_bytes().startswith(b"\xff\xd8")
            result=ws.receive_json()
            assert result["type"]=="frame" and len(result["faces"])==1
        face=result["faces"][0]
        body={"session_id":ready["session_id"],"capture_token":face["capture_token"],"name":"Desde URL"}
        person=client.post("/api/enroll",headers={"X-Local-App":"1"},json=body).json()
        for _ in range(3):
            ws.send_text("next");ws.receive_bytes();result=ws.receive_json()
        assert result["faces"][0]["person_id"]==person["id"]
        assert result["faces"][0]["label"]=="Desde URL"
    assert network_stub[0].test_closed
    assert not client.app.state.runtime.sessions


def test_remote_invalid_url_origin_and_protocol(client,network_stub):
    with pytest.raises(Exception):
        with client.websocket_connect("ws://localhost/ws/remote",headers={"origin":"https://elsewhere.test"}):pass
    with client.websocket_connect("ws://localhost/ws/remote",headers={"origin":"http://localhost"}) as ws:
        ws.send_json({"url":"file:///etc/passwd"})
        assert ws.receive_json()["type"]=="error"
    assert network_stub==[]
    with client.websocket_connect("ws://localhost/ws/remote",headers={"origin":"http://localhost"}) as ws:
        ws.send_json({"url":"https://camera.test/live"});ws.receive_json()
        ws.send_text("invalid-message")
        assert ws.receive_json()["type"]=="error"


def test_disconnect_interrupts_stalled_source(client,network_stub,monkeypatch):
    async def stalled(self):await asyncio.Event().wait()
    monkeypatch.setattr(NetworkSource,"next_frame",stalled)
    with client.websocket_connect("ws://localhost/ws/remote",headers={"origin":"http://localhost"}) as ws:
        ws.send_json({"url":"http://camera.test/slow"})
        assert ws.receive_json()["type"]=="ready"
        ws.send_text("next")
    # The server tears the session down asynchronously after the socket closes: wait (bounded) for it.
    deadline=time.monotonic()+5
    while time.monotonic()<deadline and not (network_stub[0].test_closed and not client.app.state.runtime.sessions):
        time.sleep(.01)
    assert network_stub[0].test_closed
    assert not client.app.state.runtime.sessions


def test_source_keeps_only_latest_frame():
    async def run():
        source=NetworkSource()
        source._replace(b"old");source._replace(b"new")
        assert await source.next_frame()==b"new"
        source._replace(None)
        with pytest.raises(ValueError):await source.next_frame()
    asyncio.run(run())


def test_missing_ffmpeg_has_actionable_error(monkeypatch):
    monkeypatch.setattr("shutil.which",lambda *args:None)
    async def run():
        with pytest.raises(ValueError,match="FFmpeg"):
            await NetworkSource().open("http://camera.test/live",Settings())
    asyncio.run(run())
