from io import BytesIO
import time
import numpy as np
from PIL import Image
import pytest
from face_detector.vision import decode_upload, MAX_UPLOAD_BYTES
from conftest import face, jpeg

HEADERS={"X-Local-App":"1","Content-Type":"application/octet-stream"}
JSON_HEADERS={"X-Local-App":"1"}


def analyze(client, raw=None):
    response=client.post("/api/imports/analyze",headers=HEADERS,content=raw if raw is not None else jpeg())
    assert response.status_code==200,response.text
    return response.json()


def save(client,batch,index=0,**values):
    return client.post("/api/imports/enroll",headers=JSON_HEADERS,json={
        "import_id":batch["import_id"],"capture_token":batch["faces"][index]["capture_token"],**values})


def test_photo_requires_manual_save_and_does_not_record_presence(client):
    batch=analyze(client,jpeg()+b" "*10000)  # Body larger than the ordinary 8KB JSON limit.
    assert len(batch["faces"])==1
    assert client.get("/api/people").json()==[]
    assert client.get("/api/events").json()["total"]==0
    response=save(client,batch,name="Ana desde foto")
    assert response.status_code==201
    person=response.json()
    assert person["name"]=="Ana desde foto" and person["sample_count"]==1
    assert client.get("/api/events").json()["total"]==0
    assert save(client,batch,name="Replay").status_code==400
    # Imported samples use the exact same recognition gallery as live captures.
    with client.websocket_connect("ws://localhost/ws/live",headers={"origin":"http://localhost"}) as ws:
        ws.receive_json()
        for _ in range(3):
            ws.send_bytes(jpeg());result=ws.receive_json()
        assert result["faces"][0]["person_id"]==person["id"]
        assert result["faces"][0]["label"]=="Ana desde foto"


def test_multiple_faces_are_saved_independently(client):
    client.app.state.runtime.engine.observations=[face(),face(1,[250,40,390,200])]
    batch=analyze(client)
    assert len(batch["faces"])==2
    first=save(client,batch,0,name="Ana")
    second=save(client,batch,1,name="Luis")
    assert first.status_code==second.status_code==201
    assert first.json()["id"]!=second.json()["id"]
    assert {p["name"] for p in client.get("/api/people").json()}=={"Ana","Luis"}


def test_duplicate_detection_suggestion_and_existing_id(client):
    person=save(client,analyze(client),name="Carlos").json()
    batch=analyze(client)
    assert batch["faces"][0]["suggested_person_id"]==person["id"]
    assert save(client,batch,name="Duplicate").status_code==409
    response=save(client,batch,person_id=person["id"])
    assert response.status_code==201 and response.json()["sample_count"]==2
    assert len(client.get("/api/people").json())==1


def test_failed_registration_keeps_capture_available(client):
    batch=analyze(client)
    assert save(client,batch,person_id="P-MISSING").status_code==404
    assert save(client,batch,name="Valid retry").status_code==201


def test_bad_quality_and_empty_images(client):
    client.app.state.runtime.engine.observations=[face(usable=False)]
    batch=analyze(client)
    assert not batch["faces"][0]["usable"]
    assert save(client,batch,name="Blurred").status_code==400
    client.app.state.runtime.engine.observations=[]
    batch=analyze(client)
    assert batch["import_id"] is None and batch["faces"]==[]


def test_discard_keeps_saved_samples_and_releases_unsaved_faces(client):
    client.app.state.runtime.engine.observations=[face(),face(1,[250,40,390,200])]
    batch=analyze(client)
    saved=save(client,batch,name="Saved").json()
    url=f'/api/imports/{batch["import_id"]}'
    assert client.delete(url,headers=JSON_HEADERS).status_code==204
    assert client.delete(url,headers=JSON_HEADERS).status_code==204
    assert save(client,batch,1,name="Discarded").status_code==400
    assert client.get("/api/people").json()[0]["id"]==saved["id"]
    assert client.app.state.runtime.imports.count==0


def test_expiration_token_isolation_and_model_contract(client):
    first,second=analyze(client),analyze(client)
    body={"import_id":first["import_id"],"capture_token":second["faces"][0]["capture_token"]}
    assert client.post("/api/imports/enroll",headers=JSON_HEADERS,json=body).status_code==400
    runtime=client.app.state.runtime
    runtime.imports.batches[first["import_id"]].model_key="other-model"
    assert save(client,first).status_code==409
    runtime.imports.batches[second["import_id"]].created_at=time.monotonic()-1801
    assert save(client,second).status_code==400


def test_pending_face_capacity_rejects_without_eviction(client,monkeypatch):
    monkeypatch.setattr("face_detector.imports.MAX_PENDING_FACES",1)
    first=analyze(client)
    assert client.post("/api/imports/analyze",headers=HEADERS,content=jpeg()).status_code==429
    assert save(client,first,name="Still available").status_code==201


def test_upload_rejects_invalid_oversized_and_cross_origin(client):
    assert client.post("/api/imports/analyze",headers=HEADERS,content=b"invalid").status_code==400
    assert client.post("/api/imports/analyze",headers=HEADERS,content=b"x"*(MAX_UPLOAD_BYTES+1)).status_code==413
    assert client.post("/api/imports/analyze",headers={**HEADERS,"Origin":"https://elsewhere.test"},content=jpeg()).status_code==403
    assert client.post("/api/imports/analyze",content=jpeg()).status_code==403


def test_import_unavailable_engine_does_not_create_data(client):
    client.app.state.runtime.state="error"
    assert client.post("/api/imports/analyze",headers=HEADERS,content=jpeg()).status_code==503
    assert client.app.state.runtime.imports.count==0


@pytest.mark.parametrize("fmt",["JPEG","PNG","WEBP"])
def test_uploaded_photo_formats(fmt):
    output=BytesIO();Image.new("RGB",(80,60),"red").save(output,fmt)
    assert decode_upload(output.getvalue()).size==(80,60)


def test_exif_orientation_large_photo_resize_and_invalid_format():
    output=BytesIO();image=Image.new("RGB",(80,40));exif=Image.Exif();exif[274]=6
    image.save(output,"JPEG",exif=exif)
    decoded=decode_upload(output.getvalue())
    assert decoded.size==(40,80) and decoded.info=={}
    assert decode_upload(jpeg(size=(5000,200))).size==(4096,164)
    output=BytesIO();image.save(output,"GIF")
    with pytest.raises(ValueError,match="Formato"):
        decode_upload(output.getvalue())


def test_photo_dimension_limit_rejected_before_loading(monkeypatch):
    class TooLarge:
        format="PNG"
        size=(10000,6000)
        width,height=size
        def __enter__(self):return self
        def __exit__(self,*args):pass
    monkeypatch.setattr("PIL.Image.open",lambda *a,**kw:TooLarge())
    with pytest.raises(ValueError,match="50 megapíxeles"):
        decode_upload(b"synthetic image header")
