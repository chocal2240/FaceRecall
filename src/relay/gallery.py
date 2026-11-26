import hashlib
import sqlite3
from contextlib import closing, contextmanager
from uuid import uuid4

import numpy as np

from .recognition import MODEL_VERSION, runtime_home

MATCH_THRESHOLD = 0.50
MATCH_MARGIN = 0.05


@contextmanager
def database():
    path = runtime_home() / "data" / "people.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS people (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                source_key TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS face_samples (
                person_id INTEGER NOT NULL REFERENCES people(id),
                photo_digest TEXT NOT NULL,
                model_version TEXT NOT NULL,
                feature BLOB NOT NULL,
                PRIMARY KEY (person_id, photo_digest, model_version)
            );
        """)
        with db:
            yield db


def enroll(name: str, photo: bytes, feature: np.ndarray, source_key: str | None = None) -> bool:
    name = name.strip()
    if not name or len(name) > 80:
        raise ValueError("请输入 1 至 80 个字符的姓名。")
    digest = hashlib.sha256(photo).hexdigest()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if source_key:
            row = db.execute("SELECT id FROM people WHERE source_key = ?", (source_key,)).fetchone()
        else:
            people = db.execute("SELECT id FROM people WHERE name = ? LIMIT 2", (name,)).fetchall()
            if len(people) > 1:
                raise ValueError("库中有人同名，请先区分人员再补录。")
            row = people[0] if people else None
            source_key = f"manual:{uuid4().hex}"
        if row is None:
            cursor = db.execute("INSERT INTO people (name, source_key) VALUES (?, ?)", (name, source_key))
            person_id = cursor.lastrowid
        else:
            person_id = row[0]
            if source_key and not source_key.startswith("manual:"):
                db.execute("UPDATE people SET name = ? WHERE id = ?", (name, person_id))
        cursor = db.execute(
            """
            INSERT INTO face_samples (person_id, photo_digest, model_version, feature)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(person_id, photo_digest, model_version) DO NOTHING
            """,
            (person_id, digest, MODEL_VERSION, feature.tobytes()),
        )
        return cursor.rowcount == 1


def identify(feature: np.ndarray) -> str | None:
    with database() as db:
        rows = db.execute(
            """
            SELECT p.id, p.name, s.feature
            FROM face_samples AS s JOIN people AS p ON p.id = s.person_id
            WHERE s.model_version = ?
            """,
            (MODEL_VERSION,),
        ).fetchall()
    scores: dict[int, tuple[float, str]] = {}
    for person_id, name, raw in rows:
        score = float(np.dot(feature, np.frombuffer(raw, dtype="<f4")))
        if person_id not in scores or score > scores[person_id][0]:
            scores[person_id] = (score, name)
    ranked = sorted(scores.values(), reverse=True)
    if not ranked:
        return None
    best, name = ranked[0]
    if best < MATCH_THRESHOLD or (len(ranked) > 1 and best - ranked[1][0] < MATCH_MARGIN):
        return None
    return name
