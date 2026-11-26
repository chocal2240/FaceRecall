import hashlib
import sqlite3
from contextlib import closing, contextmanager
from typing import NamedTuple
from uuid import uuid4

import numpy as np

from .recognition import MODEL_VERSION, runtime_home

MATCH_THRESHOLD = 0.50
MATCH_MARGIN = 0.05


class Match(NamedTuple):
    name: str | None
    status: str
    position: str | None = None


def _has_position_column(db: sqlite3.Connection) -> bool:
    return any(column[1] == "position" for column in db.execute("PRAGMA table_info(people)"))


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
                source_key TEXT NOT NULL UNIQUE,
                position TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS face_samples (
                person_id INTEGER NOT NULL REFERENCES people(id),
                photo_digest TEXT NOT NULL,
                model_version TEXT NOT NULL,
                feature BLOB NOT NULL,
                PRIMARY KEY (person_id, photo_digest, model_version)
            );
        """)
        if not _has_position_column(db):
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not _has_position_column(db):
                    db.execute("ALTER TABLE people ADD COLUMN position TEXT NOT NULL DEFAULT ''")
        with db:
            yield db


def enroll(name: str, photo: bytes, feature: np.ndarray, source_key: str | None = None, *, position: str = "") -> bool:
    digest = hashlib.sha256(photo).hexdigest()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        return _store_sample(db, name, digest, feature, source_key, position)


def enroll_faces(photo: bytes, samples: list[tuple[str, str | None, np.ndarray, str]]) -> int:
    digest = hashlib.sha256(photo).hexdigest()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        return sum(
            _store_sample(db, name, f"{digest}:{face_id}" if face_id else digest, feature, position=position)
            for name, face_id, feature, position in samples
        )


def fill_faculty_positions(positions: dict[str, str]) -> int:
    with database() as db:
        result = db.executemany(
            "UPDATE people SET position = ? WHERE source_key = ? AND position = ''",
            ((position, source_key) for source_key, position in positions.items()),
        )
        return result.rowcount


def _store_sample(
    db: sqlite3.Connection, name: str, digest: str, feature: np.ndarray,
    source_key: str | None = None, position: str = "",
) -> bool:
    name = name.strip()
    position = position.strip()
    if not name or len(name) > 80:
        raise ValueError("请输入 1 至 80 个字符的姓名。")
    if len(position) > 80:
        raise ValueError("职位不能超过 80 个字符。")
    if source_key:
        row = db.execute("SELECT id FROM people WHERE source_key = ?", (source_key,)).fetchone()
    else:
        people = db.execute("SELECT id FROM people WHERE name = ? LIMIT 2", (name,)).fetchall()
        if len(people) > 1:
            raise ValueError("库中有人同名，请先区分人员再补录。")
        row = people[0] if people else None
    if row is None:
        cursor = db.execute(
            "INSERT INTO people (name, source_key, position) VALUES (?, ?, ?)",
            (name, source_key or f"manual:{uuid4().hex}", position),
        )
        person_id = cursor.lastrowid
    else:
        person_id = row[0]
        if source_key:
            db.execute(
                "UPDATE people SET name = ?, position = CASE WHEN position = '' THEN ? ELSE position END WHERE id = ?",
                (name, position, person_id),
            )
        elif position:
            db.execute("UPDATE people SET position = ? WHERE id = ?", (position, person_id))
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
    return identify_many([feature])[0].name


def identify_many(features: list[np.ndarray]) -> list[Match]:
    if not features:
        return []
    with database() as db:
        rows = db.execute(
            """
            SELECT p.id, p.name, p.position, s.feature
            FROM face_samples AS s JOIN people AS p ON p.id = s.person_id
            WHERE s.model_version = ?
            """,
            (MODEL_VERSION,),
        ).fetchall()
    templates = [(pid, name, position, np.frombuffer(raw, dtype="<f4")) for pid, name, position, raw in rows]
    return [_match(feature, templates) for feature in features]


def _match(feature: np.ndarray, templates: list[tuple[int, str, str, np.ndarray]]) -> Match:
    scores: dict[int, tuple[float, str, str]] = {}
    for person_id, name, position, template in templates:
        score = float(np.dot(feature, template))
        if person_id not in scores or score > scores[person_id][0]:
            scores[person_id] = (score, name, position)
    ranked = sorted(scores.values(), reverse=True)
    if not ranked:
        return Match(None, "empty_gallery")
    best, name, position = ranked[0]
    if best < MATCH_THRESHOLD:
        return Match(None, "low_similarity")
    if len(ranked) > 1 and best - ranked[1][0] < MATCH_MARGIN:
        return Match(None, "close_matches")
    return Match(name, "matched", position or None)
