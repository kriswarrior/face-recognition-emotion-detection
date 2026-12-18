from io import BytesIO
from pathlib import Path
import json
import sqlite3
import zipfile
import numpy as np
import pytest
from face_detector.__main__ import download, main
from face_detector.db import Store


def archive():
    output=BytesIO()
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("../det_10g.onnx",b"detector"*3000)
        z.writestr("nested/w600k_r50.onnx",b"recognizer"*3000)
        z.writestr("../../outside.txt",b"must not extract")
    return output.getvalue()


def test_downloader_requires_research_scope(tmp_path,monkeypatch):
    monkeypatch.setenv("FACE_MODELS_DIR",str(tmp_path))
    with pytest.raises(ValueError,match="investigación"):
        download("buffalo_l",False)


def test_downloader_safe_extraction_atomic_install_and_manifest(tmp_path,monkeypatch):
    monkeypatch.setenv("FACE_MODELS_DIR",str(tmp_path/"models"))
    monkeypatch.setattr("urllib.request.urlopen",lambda *a,**kw:BytesIO(archive()))
    partial=tmp_path/"models/buffalo_l";partial.mkdir(parents=True)
    (partial/"incomplete.txt").write_text("previous partial installation")
    download("buffalo_l",True)
    folder=tmp_path/"models/buffalo_l"
    assert (folder/"det_10g.onnx").is_file()
    assert (folder/"w600k_r50.onnx").is_file()
    assert not (tmp_path/"outside.txt").exists()
    assert len(list((tmp_path/"models").glob("buffalo_l.partial-*")))==1
    manifest=json.loads((folder/"manifest.local.json").read_text())
    assert len(manifest["sha256"]["det_10g.onnx"])==64
    assert manifest["research_only"]
    # A complete installation makes no further network request.
    monkeypatch.setattr("urllib.request.urlopen",lambda *a,**kw:pytest.fail("unexpected download"))
    download("buffalo_l",True)


def test_cli_backup_and_no_overwrite(tmp_path,monkeypatch):
    data=tmp_path/"data";data.mkdir()
    Store(data/"registry.sqlite3")
    monkeypatch.setenv("FACE_DATA_DIR",str(data))
    output=tmp_path/"backup.sqlite3"
    monkeypatch.setattr("sys.argv",["face_detector","backup","--output",str(output)])
    assert main()==0 and output.is_file()
    assert output.stat().st_mode & 0o777 == 0o600
    assert main()==1


def test_future_schema_rejected_without_downgrade(tmp_path):
    path=tmp_path/"future.sqlite3"
    with sqlite3.connect(path) as db:db.execute("PRAGMA user_version=50")
    with pytest.raises(RuntimeError,match="no compatible"):
        Store(path)
    with sqlite3.connect(path) as db:assert db.execute("PRAGMA user_version").fetchone()[0]==50


def test_actual_onnx_runtime_cpu_computation(tmp_path):
    """Small synthetic ONNX Add graph; verifies the real installed runtime.

    Encoding uses public ONNX protobuf field numbers, not facial model weights.
    """
    import struct
    import onnxruntime as ort
    ort.disable_telemetry_events()
    def varint(number):
        result=bytearray()
        while number>127:
            result.append((number&127)|128);number>>=7
        result.append(number)
        return bytes(result)
    def integer(field,value):return varint(field<<3)+varint(value)
    def blob(field,value):
        value=value.encode() if isinstance(value,str) else value
        return varint(field<<3|2)+varint(len(value))+value
    def value_info(name):
        shape=blob(1,integer(1,1))+blob(1,integer(1,2))
        tensor_type=integer(1,1)+blob(2,shape)
        return blob(1,name)+blob(2,blob(1,tensor_type))
    node=blob(1,"X")+blob(1,"B")+blob(2,"Y")+blob(4,"Add")
    weight=integer(1,1)+integer(1,2)+integer(2,1)+blob(8,"B")+blob(9,struct.pack("<ff",1,2))
    graph=blob(1,node)+blob(2,"synthetic-runtime-test")+blob(5,weight)+blob(11,value_info("X"))+blob(12,value_info("Y"))
    model=integer(1,9)+blob(7,graph)+blob(8,integer(2,13))
    session=ort.InferenceSession(model,providers=["CPUExecutionProvider"])
    output=session.run(None,{"X":np.array([[3,4]],np.float32)})[0]
    np.testing.assert_equal(output,[[4,6]])
