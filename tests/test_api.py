import time
import pytest
from face_detector.main import create_app
from face_detector.config import Settings
from fastapi.testclient import TestClient
from conftest import jpeg, face, polling_loop

HEADERS={"X-Local-App":"1"}
WS_HEADERS={"origin":"http://localhost"}


def frame(ws):
    ws.send_bytes(jpeg())
    result=ws.receive_json()
    assert result["type"]=="frame"
    return result


def enroll(client,ws,name="Ana"):
    ready=ws.receive_json()
    result=frame(ws)
    body={"session_id":ready["session_id"],"capture_token":result["faces"][0]["capture_token"],"name":name}
    assert client.post("/api/captures/pin",headers=HEADERS,json={k:body[k] for k in ("session_id","capture_token")}).status_code==200
    response=client.post("/api/enroll",headers=HEADERS,json=body)
    assert response.status_code==201,response.text
    return response.json()


def test_status_static_and_security_headers(client):
    assert client.get("/api/status").json()["provider"]=="TEST"
    response=client.get("/")
    assert response.status_code==200 and "Cámara en vivo" in response.text
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"]=="no-store"
    for path in ["/static/app.js","/static/api.js","/static/api.html","/static/style.css","/static/icon.svg","/docs","/openapi.json"]:
        assert client.get(path).status_code==200


def test_origin_host_and_mutation_header_checks(client):
    assert client.get("/api/status",headers={"host":"evil.test"}).status_code==403
    assert client.get("/api/status",headers={"origin":"https://evil.test"}).status_code==403
    assert client.delete("/api/events").status_code==403
    assert client.delete("/api/events",headers={**HEADERS,"origin":"http://localhost"}).status_code==204


def test_request_validation_and_payload_limits(client):
    assert client.patch("/api/settings",headers=HEADERS,json={"analysis_fps":0}).status_code==422
    assert client.post("/api/enroll",headers=HEADERS,json={}).status_code==422
    assert client.patch("/api/settings",headers=HEADERS,content=b"a"*9000).status_code==413


def test_full_websocket_enrollment_rename_history_and_delete(client):
    with client.websocket_connect("ws://localhost/ws/live",headers=WS_HEADERS) as ws:
        person=enroll(client,ws)
        for _ in range(3):result=frame(ws)
        assert result["faces"][0]["label"]=="Ana"
        assert result["faces"][0]["person_id"]==person["id"]
        assert client.get("/api/events").json()["total"]==1
        assert client.patch(f'/api/people/{person["id"]}',headers=HEADERS,json={"name":"Nuevo nombre","monitored":False}).status_code==200
        for _ in range(3):result=frame(ws)
        assert result["faces"][0]["label"]=="Nuevo nombre"
        assert client.get("/api/events").json()["items"][0]["observations"]==1
        samples=client.get(f'/api/people/{person["id"]}/samples').json()
        image=client.get(f'/api/samples/{samples[0]["id"]}/image')
        assert image.headers["content-type"]=="image/jpeg"
        assert client.delete(f'/api/people/{person["id"]}',headers=HEADERS).status_code==204
        assert client.get("/api/events").json()["total"]==0
        assert client.get(f'/api/samples/{samples[0]["id"]}/image').status_code==404
        assert not frame(ws)["faces"][0]["confirmed"]


def test_pin_token_one_use_and_duplicate_registration(client):
    with client.websocket_connect("ws://localhost/ws/live",headers=WS_HEADERS) as ws:
        person=enroll(client,ws)
        session=client.app.state.runtime.sessions
        sid=next(iter(session))
        token=frame(ws)["faces"][0]["capture_token"]
        body={"session_id":sid,"capture_token":token,"name":"Duplicate"}
        assert client.post("/api/enroll",headers=HEADERS,json=body).status_code==409
        body["person_id"]=person["id"]
        assert client.post("/api/enroll",headers=HEADERS,json=body).status_code==201
        assert client.post("/api/enroll",headers=HEADERS,json=body).status_code==400
        assert client.get("/api/people").json()[0]["sample_count"]==2


def test_bad_frame_recovers_and_two_faces_processed(client):
    with client.websocket_connect("ws://localhost/ws/live",headers=WS_HEADERS) as ws:
        ws.receive_json();ws.send_bytes(b"not jpeg")
        assert ws.receive_json()["type"]=="error"
        client.app.state.runtime.engine.observations=[face(),face(1,[250,40,390,200])]
        assert len(frame(ws)["faces"])==2


def test_websocket_origin_and_session_limit(client):
    with pytest.raises(Exception):
        with client.websocket_connect("ws://localhost/ws/live",headers={"origin":"https://evil.test"}):pass
    with client.websocket_connect("ws://localhost/ws/live",headers=WS_HEADERS) as a,client.websocket_connect("ws://localhost/ws/live",headers=WS_HEADERS) as b,client.websocket_connect("ws://localhost/ws/live",headers=WS_HEADERS) as c,client.websocket_connect("ws://localhost/ws/live",headers=WS_HEADERS) as d:
        for ws in (a,b,c,d):assert ws.receive_json()["type"]=="ready"
        with client.websocket_connect("ws://localhost/ws/live",headers=WS_HEADERS) as e:
            assert e.receive_json()["type"]=="error"


def test_csv_formula_escape_and_pagination(client):
    with client.websocket_connect("ws://localhost/ws/live",headers=WS_HEADERS) as ws:
        person=enroll(client,ws,"=1+2")
        for _ in range(3):frame(ws)
        response=client.get("/api/events.csv")
        assert "'=1+2" in response.text
        assert client.get("/api/events?offset=-1").status_code==422
        assert client.get("/api/events?limit=501").status_code==422
        assert client.get("/api/events?person_id=missing").json()["total"]==0


def test_settings_apply_and_persist(client,tmp_path):
    settings=client.get("/api/status").json()["settings"]
    settings["analysis_fps"]=4
    response=client.patch("/api/settings",headers=HEADERS,json=settings)
    assert response.status_code==200
    assert (tmp_path/"config.local.json").exists()
    assert client.get("/api/status").json()["settings"]["analysis_fps"]==4
    settings["provider"]="cuda"
    assert client.patch("/api/settings",headers=HEADERS,json=settings).status_code==409


def test_missing_runtime_shows_error_and_keeps_gallery_available(store,tmp_path):
    def broken(*args):raise RuntimeError("Faltan los modelos")
    app=create_app(Settings(),store,broken)
    with TestClient(app,base_url="http://localhost",backend_options={"loop_factory":polling_loop}) as client:
        for _ in range(100):
            if app.state.runtime.state!="loading":break
            time.sleep(.005)
        assert client.get("/api/status").json()["state"]=="error"
        assert client.get("/api/people").status_code==200
        with client.websocket_connect("ws://localhost/ws/live",headers=WS_HEADERS) as ws:
            assert ws.receive_json()["type"]=="error"
