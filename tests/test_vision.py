from io import BytesIO
from unittest.mock import patch
import numpy as np
from PIL import Image
import pytest
from face_detector.config import Settings
from face_detector.vision import Engine, decode_image, align_face, CANONICAL, normalize, nms, sharpness
from conftest import jpeg


@pytest.mark.parametrize("raw",[b"",b"garbage",b"x"*1_500_001], ids=["empty","corrupt","too_large"])
def test_invalid_images_rejected(raw):
    with pytest.raises(ValueError):
        decode_image(raw)


def test_oversized_dimensions_rejected_before_decode():
    with pytest.raises(ValueError):
        decode_image(jpeg(size=(3000,1000)))


def test_valid_image_and_alignment():
    image=decode_image(jpeg())
    aligned=align_face(image,CANONICAL)
    assert aligned.size == (112,112)
    assert np.asarray(aligned).mean() > 100


def test_sharpness_separates_blur_from_texture():
    plain=Image.new("RGB",(112,112),"gray")
    pattern=Image.fromarray(np.random.default_rng(1).integers(0,255,(112,112,3),dtype=np.uint8))
    assert sharpness(plain) == 0
    assert sharpness(pattern) > 100


def test_normalization_and_nms():
    assert np.linalg.norm(normalize([3,4])) == pytest.approx(1)
    for vector in ([0,0],[float("nan"),1],[float("inf"),1]):
        with pytest.raises(ValueError):normalize(vector)
    assert nms(np.array([[0,0,100,100],[1,1,99,99],[200,200,300,300]]),np.array([.9,.8,.7])) == [0,2]
    assert nms(np.zeros((0,4)),np.zeros(0)) == []


def test_preprocessing_scrfd_decode_and_arcface_without_weights(tmp_path):
    folder=tmp_path/"buffalo_l";folder.mkdir()
    for name in ("det_10g.onnx","w600k_r50.onnx"):(folder/name).write_bytes(b"test")
    calls=[]
    class Input:
        name="input"
    class MockSession:
        def __init__(self,path,*args,**kwargs):self.det="det_10g" in path
        def get_providers(self):return ["CPUExecutionProvider"]
        def get_inputs(self):return [Input()]
        def get_outputs(self):return [None]*9 if self.det else [None]
        def run(self,_,inputs):
            tensor=inputs["input"];calls.append((self.det,tensor.copy()))
            if not self.det:
                return [np.ones((1,512),np.float32)]
            outputs=[]
            for dims in (1,4,10):
                for stride in (8,16,32):
                    outputs.append(np.zeros(((640//stride)**2*2,dims),np.float32))
            # One synthetic anchor at (160,160), bounding box (100,100)-(220,240).
            anchor=(20*80+20)*2
            outputs[0][anchor]=.99
            outputs[3][anchor]=[7.5,7.5,7.5,10]
            landmarks=np.array([[125,145],[195,145],[160,175],[135,210],[185,210]],np.float32)
            outputs[6][anchor]=((landmarks-[160,160])/8).reshape(-1)
            return outputs
    with patch("onnxruntime.InferenceSession",MockSession):
        engine=Engine(Settings(min_sharpness=0),tmp_path)
        result=engine.detect(Image.new("RGB",(640,480),(255,0,0)))
    assert len(result)==1 and result[0].usable
    assert result[0].embedding.shape == (512,)
    assert np.linalg.norm(result[0].embedding) == pytest.approx(1)
    np.testing.assert_allclose(result[0].box,[100,100,220,240])
    detector_input=calls[-2][1]
    assert detector_input.shape==(1,3,640,640)
    assert detector_input[0,0,0,0] > .9  # RGB red channel; no BGR inversion
    assert detector_input[0,1,0,0] < -.9
    assert calls[-1][1].shape==(1,3,112,112)


def test_missing_models_give_actionable_message(tmp_path):
    with pytest.raises(RuntimeError,match="instalar.sh"):
        Engine(Settings(),tmp_path)
