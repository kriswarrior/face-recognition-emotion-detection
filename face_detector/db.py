"""SQLite transaccional; fotos y vectores permanecen en un único archivo local."""
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sqlite3
import threading
import uuid
import numpy as np


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        self.path.chmod(0o600)
        self.lock = threading.RLock()
        with self.connect() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
                raise RuntimeError("La base pertenece a una versión de esquema no compatible; no se ha modificado")
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT OR IGNORE INTO metadata VALUES('schema_version','1');
            CREATE TABLE IF NOT EXISTS people(
                id TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '',
                monitored INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS samples(
                id TEXT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
                model_key TEXT NOT NULL, embedding BLOB NOT NULL, image BLOB NOT NULL,
                sharpness REAL NOT NULL, created_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS sample_person ON samples(person_id);
            CREATE TABLE IF NOT EXISTS events(
                id INTEGER PRIMARY KEY, person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
                session_id TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
                observations INTEGER NOT NULL DEFAULT 1, best_score REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS event_person_time ON events(person_id,last_seen);
            CREATE INDEX IF NOT EXISTS event_session ON events(session_id,person_id,id);
            PRAGMA user_version=1;
            """)

    @contextmanager
    def connect(self):
        with self.lock:
            db = sqlite3.connect(self.path, timeout=10)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            try:
                with db:
                    yield db
            finally:
                db.close()

    def people(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("""
                SELECT p.*, (SELECT count(*) FROM samples s WHERE s.person_id=p.id) sample_count,
                (SELECT id FROM samples s WHERE s.person_id=p.id ORDER BY created_at DESC LIMIT 1) cover_id,
                (SELECT max(last_seen) FROM events e WHERE e.person_id=p.id) last_seen
                FROM people p ORDER BY p.created_at DESC
            """)]

    def person(self, person_id):
        return next((p for p in self.people() if p["id"] == person_id), None)

    def enroll(self, embedding, image, model_key, sharpness, limit, name="", person_id=None):
        with self.connect() as db:
            if person_id:
                if not db.execute("SELECT 1 FROM people WHERE id=?", (person_id,)).fetchone():
                    raise LookupError("La persona ya no existe")
            else:
                person_id = "P-" + uuid.uuid4().hex[:12].upper()
                db.execute("INSERT INTO people VALUES(?,?,1,?)", (person_id, name, utcnow()))
            count = db.execute("SELECT count(*) FROM samples WHERE person_id=?", (person_id,)).fetchone()[0]
            if count >= limit:
                raise ValueError(f"Máximo de {limit} muestras por persona; elimina una antes de añadir otra")
            # A person can have samples from several explicit model contracts.
            sample_id = uuid.uuid4().hex
            db.execute("INSERT INTO samples VALUES(?,?,?,?,?,?,?)", (
                sample_id, person_id, model_key, np.asarray(embedding, dtype="<f4").tobytes(),
                image, sharpness, utcnow()))
        return person_id

    def update_person(self, person_id, name, monitored):
        with self.connect() as db:
            if not db.execute("UPDATE people SET name=?,monitored=? WHERE id=?",
                              (name, int(monitored), person_id)).rowcount:
                raise LookupError("Persona no encontrada")

    def delete_person(self, person_id):
        with self.connect() as db:
            if not db.execute("DELETE FROM people WHERE id=?", (person_id,)).rowcount:
                raise LookupError("Persona no encontrada")

    def samples(self, person_id):
        with self.connect() as db:
            return [dict(r) for r in db.execute(
                "SELECT id,model_key,sharpness,created_at FROM samples WHERE person_id=? ORDER BY created_at DESC",
                (person_id,))]

    def sample_image(self, sample_id):
        with self.connect() as db:
            row = db.execute("SELECT image FROM samples WHERE id=?", (sample_id,)).fetchone()
            return row[0] if row else None

    def delete_sample(self, sample_id):
        with self.connect() as db:
            if not db.execute("DELETE FROM samples WHERE id=?", (sample_id,)).rowcount:
                raise LookupError("Muestra no encontrada")

    def gallery(self, model_key):
        with self.connect() as db:
            return [(r["person_id"], np.frombuffer(r["embedding"], dtype="<f4").copy()) for r in db.execute(
                "SELECT person_id,embedding FROM samples WHERE model_key=?", (model_key,))]

    def record(self, person_id, session_id, score, gap_seconds, now=None):
        now = now or utcnow()
        with self.connect() as db:
            person = db.execute("SELECT monitored FROM people WHERE id=?", (person_id,)).fetchone()
            if not person or not person[0]:
                return
            row = db.execute("SELECT * FROM events WHERE person_id=? AND session_id=? ORDER BY id DESC LIMIT 1",
                             (person_id, session_id)).fetchone()
            if row and (datetime.fromisoformat(now) - datetime.fromisoformat(row["last_seen"])).total_seconds() <= gap_seconds:
                db.execute("UPDATE events SET last_seen=?,observations=observations+1,best_score=max(best_score,?) WHERE id=?",
                           (now, score, row["id"]))
            else:
                db.execute("INSERT INTO events(person_id,session_id,first_seen,last_seen,best_score) VALUES(?,?,?,?,?)",
                           (person_id, session_id, now, now, score))

    def events(self, person_id=None, offset=0, limit=100):
        where, args = ("WHERE e.person_id=?", [person_id]) if person_id else ("", [])
        with self.connect() as db:
            total = db.execute(f"SELECT count(*) FROM events e {where}", args).fetchone()[0]
            rows = db.execute(f"""SELECT e.*,p.name FROM events e JOIN people p ON p.id=e.person_id
                {where} ORDER BY e.last_seen DESC,e.id DESC LIMIT ? OFFSET ?""", [*args, limit, offset])
            return {"total": total, "items": [dict(r) for r in rows]}

    def purge(self, retention_days):
        cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat(timespec="milliseconds")
        with self.connect() as db:
            return db.execute("DELETE FROM events WHERE last_seen<?", (cutoff,)).rowcount

    def clear_events(self):
        with self.connect() as db:
            db.execute("DELETE FROM events")

    def backup(self, destination):
        with self.connect() as source, sqlite3.connect(destination) as target:
            source.backup(target)
