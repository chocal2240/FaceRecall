"""SQLite persistence. One atomic transaction per enrollment; no raw upload retention."""
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import uuid
import numpy as np

from .config import DomainError
from .engine import FaceSample


def now():
    return datetime.now(timezone.utc).isoformat()


def clean_text(value: str, field: str, maximum: int, required=False):
    value = value.strip()
    if (required and not value) or len(value) > maximum or any(ord(c) < 32 and c not in "\n\t" for c in value):
        raise DomainError("invalid_field", f"{field}填写不正确（最多 {maximum} 字）。")
    return value


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
                raise RuntimeError("Unsupported database version")
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS people (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
                    person_key TEXT UNIQUE, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS samples (
                    id TEXT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
                    image_hash TEXT NOT NULL, model_id TEXT NOT NULL, embedding BLOB NOT NULL,
                    thumbnail BLOB NOT NULL, created_at TEXT NOT NULL,
                    UNIQUE(image_hash, model_id)
                );
                CREATE INDEX IF NOT EXISTS samples_person ON samples(person_id);
                PRAGMA user_version=1;
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def people(self, model_id: str):
        with self.connect() as db:
            rows = db.execute("""SELECT p.*, COUNT(s.id) AS sample_count,
                COALESCE(SUM(CASE WHEN s.model_id=? THEN 1 ELSE 0 END),0) AS active_sample_count,
                (SELECT id FROM samples WHERE person_id=p.id ORDER BY created_at DESC LIMIT 1) AS thumbnail_id
                FROM people p LEFT JOIN samples s ON p.id=s.person_id
                GROUP BY p.id ORDER BY p.created_at DESC""", (model_id,)).fetchall()
            return [dict(row) for row in rows]

    def person(self, person_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM people WHERE id=?", (person_id,)).fetchone()
            if not row:
                raise DomainError("person_not_found", "该人员记录已不存在，请刷新。", 404)
            result = dict(row)
            result["samples"] = [dict(r) for r in db.execute("SELECT id,model_id,created_at FROM samples WHERE person_id=? ORDER BY created_at DESC", (person_id,))]
            return result

    def enroll(self, name: str, notes: str, sample: FaceSample, model_id: str, person_id=None, person_key=None):
        name = clean_text(name, "姓名", 80, True)
        notes = clean_text(notes, "备注", 500)
        person_key = clean_text(person_key or "", "人员编号", 100) or None
        vector = np.asarray(sample.embedding, dtype="<f4")
        if vector.shape != (512,) or not np.isfinite(vector).all() or abs(float(np.linalg.norm(vector)) - 1) > 1e-3:
            raise DomainError("invalid_embedding", "特征数据格式异常。", 500)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = None
            if person_id:
                existing = db.execute("SELECT * FROM people WHERE id=?", (person_id,)).fetchone()
                if not existing:
                    raise DomainError("person_not_found", "请选择有效人员后补充照片。", 404)
            elif person_key:
                existing = db.execute("SELECT * FROM people WHERE person_key=?", (person_key,)).fetchone()
                if existing and existing["name"] != name:
                    raise DomainError("person_key_conflict", "同一人员编号对应了不同姓名，请核对名单。", 409)
            target_id = existing["id"] if existing else uuid.uuid4().hex
            duplicate = db.execute("SELECT person_id FROM samples WHERE image_hash=? AND model_id=?", (sample.image_hash, model_id)).fetchone()
            if duplicate:
                if duplicate["person_id"] == target_id:
                    return {"person_id": target_id, "status": "skipped", "message": "该照片已录入"}
                raise DomainError("duplicate_photo", "该照片已经属于另一条人员记录，请核对或选择为原人员补图。", 409)
            timestamp = now()
            if not existing:
                db.execute("INSERT INTO people VALUES (?,?,?,?,?,?)", (target_id, name, notes, person_key, timestamp, timestamp))
            sample_id = uuid.uuid4().hex
            db.execute("INSERT INTO samples VALUES (?,?,?,?,?,?,?)", (sample_id, target_id, sample.image_hash, model_id, vector.tobytes(), sample.thumbnail, timestamp))
            db.execute("UPDATE people SET updated_at=? WHERE id=?", (timestamp, target_id))
            return {"person_id": target_id, "sample_id": sample_id, "status": "created", "message": "录入成功"}

    def update(self, person_id, name, notes):
        name, notes = clean_text(name, "姓名", 80, True), clean_text(notes, "备注", 500)
        with self.connect() as db:
            changed = db.execute("UPDATE people SET name=?,notes=?,updated_at=? WHERE id=?", (name, notes, now(), person_id)).rowcount
            if not changed:
                raise DomainError("person_not_found", "人员记录不存在。", 404)

    def delete_person(self, person_id):
        with self.connect() as db:
            if not db.execute("DELETE FROM people WHERE id=?", (person_id,)).rowcount:
                raise DomainError("person_not_found", "人员记录不存在。", 404)

    def delete_sample(self, sample_id):
        with self.connect() as db:
            if not db.execute("DELETE FROM samples WHERE id=?", (sample_id,)).rowcount:
                raise DomainError("sample_not_found", "照片记录不存在。", 404)

    def thumbnail(self, sample_id):
        with self.connect() as db:
            row = db.execute("SELECT thumbnail FROM samples WHERE id=?", (sample_id,)).fetchone()
            if not row:
                raise DomainError("sample_not_found", "照片记录不存在。", 404)
            return row[0]

    def gallery(self, model_id):
        with self.connect() as db:
            return db.execute("SELECT s.embedding,p.id,p.name,p.notes FROM samples s JOIN people p ON p.id=s.person_id WHERE model_id=?", (model_id,)).fetchall()

    def backup(self, target: Path):
        with self.connect() as db, closing(sqlite3.connect(target)) as output:
            db.backup(output)
