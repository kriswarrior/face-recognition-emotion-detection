from datetime import datetime, timezone, timedelta
import sqlite3
import pytest
from face_detector.db import Store
from conftest import face, vector


def enroll(store, **kw):
    f = face()
    return store.enroll(f.embedding, f.image, "test:model-v1", f.sharpness, 30, **kw)


def test_enrollment_persists_with_stable_id(store):
    pid = enroll(store, name="Ana")
    reopened = Store(store.path)
    assert reopened.person(pid)["name"] == "Ana"
    assert reopened.person(pid)["sample_count"] == 1
    assert len(reopened.gallery("test:model-v1")) == 1
    assert reopened.gallery("another:model") == []


def test_sample_limit_rolls_back(store):
    pid = enroll(store)
    with pytest.raises(ValueError):
        store.enroll(vector(), b"img", "m", 100, 1, person_id=pid)
    assert store.person(pid)["sample_count"] == 1


def test_missing_person_does_not_create_orphan(store):
    with pytest.raises(LookupError):
        enroll(store, person_id="P-missing")
    assert store.people() == []


def test_person_rename_and_pause(store):
    pid = enroll(store)
    store.update_person(pid, "Renombrada", False)
    store.record(pid, "session", .8, 10)
    assert store.person(pid)["name"] == "Renombrada"
    assert store.events()["total"] == 0


def test_continuous_events_group_and_absence_opens_new_event(store):
    pid = enroll(store)
    now = datetime.now(timezone.utc)
    for seconds, score in [(0,.6),(1,.7),(9,.65),(25,.8)]:
        store.record(pid, "s", score, 10, (now+timedelta(seconds=seconds)).isoformat())
    result = store.events()
    assert result["total"] == 2
    assert result["items"][1]["observations"] == 3
    assert result["items"][1]["best_score"] == .7


def test_sessions_do_not_merge_events(store):
    pid = enroll(store)
    store.record(pid, "one", .7, 10)
    store.record(pid, "two", .7, 10)
    assert store.events()["total"] == 2


def test_delete_cascades_and_sample_delete_preserves_person(store):
    pid = enroll(store)
    store.record(pid, "s", .8, 10)
    sample = store.samples(pid)[0]["id"]
    store.delete_sample(sample)
    assert store.person(pid)["sample_count"] == 0
    assert store.sample_image(sample) is None
    store.delete_person(pid)
    assert store.events()["total"] == 0
    assert store.people() == []


def test_retention_and_backup(store, tmp_path):
    pid = enroll(store)
    old = (datetime.now(timezone.utc)-timedelta(days=100)).isoformat()
    store.record(pid, "old", .8, 10, old)
    store.record(pid, "recent", .9, 10)
    assert store.purge(90) == 1
    output = tmp_path / "backup.sqlite3"
    store.backup(output)
    restored = Store(output)
    assert restored.person(pid)["sample_count"] == 1
    assert restored.events()["total"] == 1
    with sqlite3.connect(output) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
