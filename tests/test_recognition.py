import time
import numpy as np
import pytest
from face_detector.config import Settings
from face_detector.recognition import Gallery, Session
from conftest import face, vector

MODEL = "test:model-v1"


def add(store, index=0, name=""):
    f = face(index)
    return store.enroll(f.embedding, f.image, MODEL, f.sharpness, 30, name)


def test_margin_compares_people_not_samples(store):
    pid = add(store)
    f = face()
    store.enroll(f.embedding, f.image, MODEL, 100, 30, person_id=pid)
    assert Gallery(store, MODEL).match(vector(), .48, .08)[0] == pid


def test_ambiguous_faces_are_unknown(store):
    add(store)
    add(store)
    pid, _, reason = Gallery(store, MODEL).match(vector(), .48, .08)
    assert pid is None and "ambigua" in reason


def test_unknown_face_stays_unknown(store):
    add(store)
    assert Gallery(store, MODEL).match(vector(1), .48, .08)[0] is None


def test_consecutive_confirmation_and_history(store):
    pid = add(store, name="Carlos")
    session, gallery, settings = Session(), Gallery(store, MODEL), Settings()
    for index in range(3):
        result = session.process([face()], gallery, settings, store, MODEL)
        assert result[0]["confirmed"] == (index == 2)
    assert result[0]["label"] == "Carlos"
    assert result[0]["person_id"] == pid
    assert store.events()["total"] == 1
    result = session.process([face(1)], gallery, settings, store, MODEL)
    assert not result[0]["confirmed"]  # no stale identity after mismatch


def test_missing_frame_resets_confirmation(store):
    add(store)
    session, gallery, settings = Session(), Gallery(store, MODEL), Settings(confirmation_frames=2)
    session.process([face()], gallery, settings, store, MODEL)
    session.process([], gallery, settings, store, MODEL)
    assert not session.process([face()], gallery, settings, store, MODEL)[0]["confirmed"]


def test_multiple_faces_keep_distinct_identities_when_order_reverses(store):
    p1, p2 = add(store, 0, "Ana"), add(store, 1, "Luis")
    session, gallery, settings = Session(), Gallery(store, MODEL), Settings(confirmation_frames=1)
    a, b = face(0), face(1, [250,40,390,200])
    first = session.process([a,b], gallery, settings, store, MODEL)
    second = session.process([b,a], gallery, settings, store, MODEL)
    assert [f["person_id"] for f in first] == [p1,p2]
    assert [f["person_id"] for f in second] == [p2,p1]
    assert first[0]["track_id"] == second[1]["track_id"]
    assert first[1]["track_id"] == second[0]["track_id"]


def test_identity_not_duplicated_in_frame(store):
    add(store)
    session = Session()
    faces = session.process([face(),face(0,[250,40,390,200])], Gallery(store,MODEL),
                            Settings(confirmation_frames=1), store, MODEL)
    assert sum(f["confirmed"] for f in faces) == 1
    assert len({f["track_id"] for f in faces}) == 2


def test_bad_quality_never_recognized_or_logged(store):
    add(store)
    result = Session().process([face(usable=False)], Gallery(store,MODEL),
                               Settings(confirmation_frames=1), store, MODEL)
    assert not result[0]["confirmed"]
    assert store.events()["total"] == 0


def test_capture_pinned_survives_rolling_cache(store):
    session, gallery = Session(), Gallery(store,MODEL)
    token = session.process([face()],gallery,Settings(),store,MODEL)[0]["capture_token"]
    session.pin(token)
    for _ in range(210):
        session.process([face(1)],gallery,Settings(),store,MODEL)
    assert token not in session.captures
    assert np.array_equal(session.capture(token)[0].embedding,vector())
    timestamp,f,m = session.pinned[token]
    session.pinned[token] = (time.monotonic()-61,f,m)
    with pytest.raises(ValueError):
        session.capture(token)


def test_temporary_tracks_expire(store):
    session, gallery = Session(), Gallery(store, MODEL)
    first = session.process([face()],gallery,Settings(),store,MODEL,now=10)
    second = session.process([face()],gallery,Settings(),store,MODEL,now=20)
    assert first[0]["track_id"] != second[0]["track_id"]
