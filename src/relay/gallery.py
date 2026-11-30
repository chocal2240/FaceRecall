from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sqlite3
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
    person_id: int | None = None
    affiliation: str | None = None
    title: str | None = None
    notes: str | None = None
    score: float | None = None
    candidate_gap: float | None = None
    thumbnail_id: int | None = None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def format_display_title(affiliation: str | None, position: str | None) -> str:
    aff = (affiliation or "").strip()
    pos = (position or "").strip()
    if aff and pos:
        if pos.startswith(aff):
            return pos
        if aff[-1].isascii() and pos[0].isascii():
            return f"{aff} {pos}"
        return f"{aff}{pos}"
    return aff or pos


def _clean_text(value: str | None, label: str, maximum: int, *, required: bool = False) -> str:
    text = (value or "").strip()
    if required and not text:
        raise ValueError(f"请输入 1 至 {maximum} 个字符的{label}。")
    if len(text) > maximum:
        raise ValueError(f"{label}不能超过 {maximum} 个字符。")
    if any(ord(char) < 32 and char not in "\n\t" for char in text):
        raise ValueError(f"{label}包含无效控制字符。")
    return text


def _table_columns(db: sqlite3.Connection, table: str) -> set[str]:
    return {column[1] for column in db.execute(f"PRAGMA table_info({table})")}


def _ensure_columns(db: sqlite3.Connection) -> None:
    people_cols = _table_columns(db, "people")
    sample_cols = _table_columns(db, "face_samples")
    pending: list[str] = []
    if "position" not in people_cols:
        pending.append("ALTER TABLE people ADD COLUMN position TEXT NOT NULL DEFAULT ''")
    if "affiliation" not in people_cols:
        pending.append("ALTER TABLE people ADD COLUMN affiliation TEXT NOT NULL DEFAULT ''")
    if "notes" not in people_cols:
        pending.append("ALTER TABLE people ADD COLUMN notes TEXT NOT NULL DEFAULT ''")
    if "created_at" not in people_cols:
        pending.append("ALTER TABLE people ADD COLUMN created_at TEXT NOT NULL DEFAULT ''")
    if "updated_at" not in people_cols:
        pending.append("ALTER TABLE people ADD COLUMN updated_at TEXT NOT NULL DEFAULT ''")
    if "thumbnail" not in sample_cols:
        pending.append("ALTER TABLE face_samples ADD COLUMN thumbnail BLOB")
    if "created_at" not in sample_cols:
        pending.append("ALTER TABLE face_samples ADD COLUMN created_at TEXT NOT NULL DEFAULT ''")
    if not pending:
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        people_cols = _table_columns(db, "people")
        sample_cols = _table_columns(db, "face_samples")
        for statement in pending:
            table = "people" if " people " in statement else "face_samples"
            col = statement.split("ADD COLUMN ")[1].split()[0]
            if col not in (people_cols if table == "people" else sample_cols):
                db.execute(statement)


def database_path() -> Path:
    return runtime_home() / "data" / "people.sqlite3"


@contextmanager
def database():
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=15)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS people (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                source_key TEXT NOT NULL UNIQUE,
                position TEXT NOT NULL DEFAULT '',
                affiliation TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS face_samples (
                person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
                photo_digest TEXT NOT NULL,
                model_version TEXT NOT NULL,
                feature BLOB NOT NULL,
                thumbnail BLOB,
                created_at TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (person_id, photo_digest, model_version)
            );
        """)
        _ensure_columns(db)
        with db:
            yield db


def enroll(
    name: str,
    photo: bytes,
    feature: np.ndarray,
    source_key: str | None = None,
    *,
    position: str = "",
    affiliation: str = "",
    notes: str = "",
    thumbnail: bytes | None = None,
) -> bool:
    digest = hashlib.sha256(photo).hexdigest()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        _, added = _store_sample(
            db,
            name,
            digest,
            feature,
            source_key=source_key,
            position=position,
            affiliation=affiliation,
            notes=notes,
            thumbnail=thumbnail,
        )
        return added


def enroll_person(
    name: str,
    photo: bytes,
    feature: np.ndarray,
    *,
    affiliation: str = "",
    position: str = "",
    notes: str = "",
    person_id: int | None = None,
    source_key: str | None = None,
    thumbnail: bytes | None = None,
    strict_source_name: bool = False,
    digest_suffix: str | None = None,
) -> dict:
    base_digest = hashlib.sha256(photo).hexdigest()
    digest = f"{base_digest}:{digest_suffix}" if digest_suffix else base_digest
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        pid, added = _store_sample(
            db,
            name,
            digest,
            feature,
            source_key=source_key,
            position=position,
            affiliation=affiliation,
            notes=notes,
            person_id=person_id,
            thumbnail=thumbnail,
            strict_source_name=strict_source_name,
        )
        return {
            "person_id": pid,
            "status": "created" if added else "skipped",
            "message": "已保存到人员库" if added else "该人员已录入过这张照片，已自动跳过",
        }


def enroll_faces(photo: bytes, samples: list[tuple]) -> int:
    digest = hashlib.sha256(photo).hexdigest()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        added_total = 0
        for item in samples:
            if len(item) == 4:
                name, face_id, feature, position = item
                affiliation, notes, thumbnail = "", "", None
            else:
                name, face_id, feature, position, affiliation, notes, thumbnail = item
            _, added = _store_sample(
                db,
                name,
                f"{digest}:{face_id}" if face_id else digest,
                feature,
                position=position,
                affiliation=affiliation,
                notes=notes,
                thumbnail=thumbnail,
            )
            added_total += int(added)
        return added_total


def fill_faculty_positions(positions: dict[str, str]) -> int:
    with database() as db:
        result = db.executemany(
            "UPDATE people SET position = ?, updated_at = ? WHERE source_key = ? AND position = ''",
            ((position, _now_iso(), source_key) for source_key, position in positions.items()),
        )
        return result.rowcount


def update_faculty_metadata(
    records: dict[str, dict[str, str]],
    thumbnails: dict[str, bytes] | None = None,
) -> tuple[int, int]:
    """Update affiliation, position, notes (and optional missing thumbnails) for faculty entries."""
    now = _now_iso()
    updated_people = 0
    updated_thumbs = 0
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        for source_key, meta in records.items():
            row = db.execute(
                "SELECT id, affiliation, position, notes FROM people WHERE source_key = ?",
                (source_key,),
            ).fetchone()
            if row is None:
                continue
            pid, cur_aff, cur_pos, cur_notes = row
            new_aff = (meta.get("affiliation") or "").strip() or cur_aff
            new_pos = (meta.get("position") or "").strip() or cur_pos
            new_notes = (meta.get("notes") or "").strip() or cur_notes
            if (new_aff, new_pos, new_notes) != (cur_aff, cur_pos, cur_notes):
                db.execute(
                    "UPDATE people SET affiliation = ?, position = ?, notes = ?, updated_at = ? WHERE id = ?",
                    (new_aff, new_pos, new_notes, now, pid),
                )
                updated_people += 1
            if thumbnails and source_key in thumbnails:
                cursor = db.execute(
                    "UPDATE face_samples SET thumbnail = ? WHERE person_id = ? AND thumbnail IS NULL",
                    (thumbnails[source_key], pid),
                )
                updated_thumbs += cursor.rowcount
    return updated_people, updated_thumbs


def _store_sample(
    db: sqlite3.Connection,
    name: str,
    digest: str,
    feature: np.ndarray,
    source_key: str | None = None,
    position: str = "",
    affiliation: str = "",
    notes: str = "",
    person_id: int | None = None,
    thumbnail: bytes | None = None,
    strict_source_name: bool = False,
) -> tuple[int, bool]:
    name = _clean_text(name, "姓名", 80, required=True)
    affiliation = _clean_text(affiliation, "院校或单位", 80)
    position = _clean_text(position, "职称或职务", 80)
    notes = _clean_text(notes, "备注", 500)
    now = _now_iso()

    if person_id is not None:
        row = db.execute("SELECT id, name FROM people WHERE id = ?", (person_id,)).fetchone()
        if row is None:
            raise ValueError("未找到指定的人员记录。")
        pid = row[0]
        db.execute("UPDATE people SET updated_at = ? WHERE id = ?", (now, pid))
    elif source_key:
        row = db.execute("SELECT id, name FROM people WHERE source_key = ?", (source_key,)).fetchone()
        if row is None:
            cursor = db.execute(
                """
                INSERT INTO people (name, source_key, position, affiliation, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (name, source_key, position, affiliation, notes, now, now),
            )
            pid = int(cursor.lastrowid)
        else:
            pid, existing_name = row[0], row[1]
            if strict_source_name and existing_name != name:
                raise ValueError(f"人员编号 {source_key} 已对应「{existing_name}」，与当前姓名「{name}」冲突。")
            db.execute(
                """
                UPDATE people
                SET name = ?,
                    affiliation = CASE WHEN ? != '' THEN ? ELSE affiliation END,
                    position = CASE WHEN ? != '' THEN ? ELSE position END,
                    notes = CASE WHEN ? != '' THEN ? ELSE notes END,
                    updated_at = ?
                WHERE id = ?
                """,
                (name, affiliation, affiliation, position, position, notes, notes, now, pid),
            )
    else:
        people = db.execute("SELECT id FROM people WHERE name = ? LIMIT 2", (name,)).fetchall()
        if len(people) > 1:
            raise ValueError("库中有人同名，请在人员库中选择对应人员后再补充照片。")
        row = people[0] if people else None
        if row is None:
            cursor = db.execute(
                """
                INSERT INTO people (name, source_key, position, affiliation, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (name, f"manual:{uuid4().hex}", position, affiliation, notes, now, now),
            )
            pid = int(cursor.lastrowid)
        else:
            pid = row[0]
            db.execute(
                """
                UPDATE people
                SET affiliation = CASE WHEN ? != '' THEN ? ELSE affiliation END,
                    position = CASE WHEN ? != '' THEN ? ELSE position END,
                    notes = CASE WHEN ? != '' THEN ? ELSE notes END,
                    updated_at = ?
                WHERE id = ?
                """,
                (affiliation, affiliation, position, position, notes, notes, now, pid),
            )

    cursor = db.execute(
        """
        INSERT INTO face_samples (person_id, photo_digest, model_version, feature, thumbnail, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(person_id, photo_digest, model_version) DO NOTHING
        """,
        (pid, digest, MODEL_VERSION, feature.tobytes(), thumbnail, now),
    )
    if cursor.rowcount == 0 and thumbnail is not None:
        db.execute(
            """
            UPDATE face_samples SET thumbnail = ?
            WHERE person_id = ? AND photo_digest = ? AND model_version = ? AND thumbnail IS NULL
            """,
            (thumbnail, pid, digest, MODEL_VERSION),
        )
    return pid, cursor.rowcount == 1


def gallery_stats() -> dict[str, int]:
    with database() as db:
        people_count = db.execute("SELECT COUNT(*) FROM people").fetchone()[0]
        sample_count = db.execute("SELECT COUNT(*) FROM face_samples").fetchone()[0]
        active_sample_count = db.execute(
            "SELECT COUNT(*) FROM face_samples WHERE model_version = ?", (MODEL_VERSION,)
        ).fetchone()[0]
    return {
        "people_count": int(people_count),
        "sample_count": int(sample_count),
        "active_sample_count": int(active_sample_count),
    }


def list_people() -> list[dict]:
    with database() as db:
        rows = db.execute(
            """
            SELECT p.id, p.name, p.affiliation, p.position, p.notes, p.source_key, p.updated_at,
                   COUNT(s.rowid) AS sample_count,
                   SUM(CASE WHEN s.model_version = ? THEN 1 ELSE 0 END) AS active_sample_count,
                   MAX(CASE WHEN s.thumbnail IS NOT NULL THEN s.rowid ELSE NULL END) AS thumbnail_id
            FROM people AS p
            LEFT JOIN face_samples AS s ON s.person_id = p.id
            GROUP BY p.id
            ORDER BY p.id ASC
            """,
            (MODEL_VERSION,),
        ).fetchall()
    items = []
    for pid, name, affiliation, position, notes, source_key, updated_at, sample_count, active_count, thumb_id in rows:
        items.append({
            "id": pid,
            "name": name,
            "affiliation": affiliation,
            "position": position,
            "display_title": format_display_title(affiliation, position),
            "notes": notes,
            "source_key": source_key,
            "updated_at": updated_at,
            "sample_count": int(sample_count or 0),
            "active_sample_count": int(active_count or 0),
            "thumbnail_id": int(thumb_id) if thumb_id is not None else None,
        })
    return items


def get_person(person_id: int) -> dict | None:
    with database() as db:
        row = db.execute(
            "SELECT id, name, affiliation, position, notes, source_key, created_at, updated_at FROM people WHERE id = ?",
            (person_id,),
        ).fetchone()
        if row is None:
            return None
        pid, name, affiliation, position, notes, source_key, created_at, updated_at = row
        samples = db.execute(
            """
            SELECT rowid, model_version, thumbnail IS NOT NULL, created_at
            FROM face_samples
            WHERE person_id = ?
            ORDER BY rowid DESC
            """,
            (person_id,),
        ).fetchall()
    return {
        "id": pid,
        "name": name,
        "affiliation": affiliation,
        "position": position,
        "display_title": format_display_title(affiliation, position),
        "notes": notes,
        "source_key": source_key,
        "created_at": created_at,
        "updated_at": updated_at,
        "samples": [
            {
                "id": int(sample_id),
                "model_version": model_version,
                "active": model_version == MODEL_VERSION,
                "has_thumbnail": bool(has_thumb),
                "created_at": created,
            }
            for sample_id, model_version, has_thumb, created in samples
        ],
    }


def update_person(
    person_id: int,
    *,
    name: str,
    affiliation: str = "",
    position: str = "",
    notes: str = "",
) -> bool:
    clean_name = _clean_text(name, "姓名", 80, required=True)
    clean_aff = _clean_text(affiliation, "院校或单位", 80)
    clean_pos = _clean_text(position, "职称或职务", 80)
    clean_notes = _clean_text(notes, "备注", 500)
    with database() as db:
        cursor = db.execute(
            """
            UPDATE people
            SET name = ?, affiliation = ?, position = ?, notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (clean_name, clean_aff, clean_pos, clean_notes, _now_iso(), person_id),
        )
        return cursor.rowcount == 1


def delete_person(person_id: int) -> bool:
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM face_samples WHERE person_id = ?", (person_id,))
        cursor = db.execute("DELETE FROM people WHERE id = ?", (person_id,))
        return cursor.rowcount == 1


def delete_sample(sample_id: int) -> bool:
    with database() as db:
        cursor = db.execute("DELETE FROM face_samples WHERE rowid = ?", (sample_id,))
        return cursor.rowcount == 1


def get_sample_thumbnail(sample_id: int) -> bytes | None:
    with database() as db:
        row = db.execute("SELECT thumbnail FROM face_samples WHERE rowid = ?", (sample_id,)).fetchone()
    if row is None or row[0] is None:
        return None
    return bytes(row[0])


def enroll_feature(
    name: str,
    feature: np.ndarray,
    *,
    affiliation: str = "",
    position: str = "",
    notes: str = "",
    source_key: str | None = None,
    strict_source_name: bool = False,
) -> dict:
    """Store a pre-extracted 128-D normalized SFace feature (e.g. from JSON import)."""
    vec = np.asarray(feature, dtype="<f4").reshape(-1)
    norm = float(np.linalg.norm(vec))
    if vec.size != 128 or not np.isfinite(vec).all() or norm < 1e-6:
        raise ValueError("特征向量无效，需为 128 维有效浮点数。")
    vec = (vec / norm).astype("<f4")
    digest = "vec:" + hashlib.sha256(vec.tobytes()).hexdigest()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        pid, added = _store_sample(
            db,
            name,
            digest,
            vec,
            source_key=source_key,
            position=position,
            affiliation=affiliation,
            notes=notes,
            strict_source_name=strict_source_name,
        )
        return {
            "person_id": pid,
            "status": "created" if added else "skipped",
            "message": "已导入特征向量" if added else "特征已存在，已自动跳过",
        }


def export_gallery_payload() -> dict:
    with database() as db:
        rows = db.execute(
            """
            SELECT p.id, p.name, p.affiliation, p.position, p.notes, s.feature
            FROM people AS p
            JOIN face_samples AS s ON s.person_id = p.id
            WHERE s.model_version = ?
            ORDER BY p.id ASC, s.rowid ASC
            """,
            (MODEL_VERSION,),
        ).fetchall()
    grouped: dict[int, dict] = {}
    for pid, name, affiliation, position, notes, raw in rows:
        vec = np.frombuffer(raw, dtype="<f4")
        if vec.shape != (128,) or not np.isfinite(vec).all():
            continue
        entry = grouped.setdefault(
            pid,
            {
                "id": f"faculty-{pid}",
                "name": name,
                "affiliation": affiliation,
                "position": format_display_title(affiliation, position)[:80],
                "title": position,
                "notes": notes,
                "samples": [],
            },
        )
        entry["samples"].append([round(float(v), 6) for v in vec])
    return {"modelVersion": MODEL_VERSION, "people": list(grouped.values())}


def backup_database(destination: Path) -> None:
    with database() as source:
        with closing(sqlite3.connect(destination)) as target:
            source.backup(target)


def identify(feature: np.ndarray) -> str | None:
    return identify_many([feature])[0].name


def identify_many(features: list[np.ndarray]) -> list[Match]:
    if not features:
        return []
    with database() as db:
        rows = db.execute(
            """
            SELECT p.id, p.name, p.affiliation, p.position, p.notes, s.feature,
                   CASE WHEN s.thumbnail IS NOT NULL THEN s.rowid ELSE NULL END AS thumb_id
            FROM face_samples AS s JOIN people AS p ON p.id = s.person_id
            WHERE s.model_version = ?
            """,
            (MODEL_VERSION,),
        ).fetchall()
    templates = [
        (pid, name, affiliation, position, notes, np.frombuffer(raw, dtype="<f4"), thumb_id)
        for pid, name, affiliation, position, notes, raw, thumb_id in rows
    ]
    return [_match(feature, templates) for feature in features]


def _match(
    feature: np.ndarray,
    templates: list[tuple[int, str, str, str, str, np.ndarray, int | None]],
) -> Match:
    scores: dict[int, tuple[float, int, str, str, str, str, int | None]] = {}
    person_thumbs: dict[int, int] = {}
    for person_id, name, affiliation, position, notes, template, thumb_id in templates:
        if thumb_id is not None and person_id not in person_thumbs:
            person_thumbs[person_id] = int(thumb_id)
        if template.shape != (128,) or not np.isfinite(template).all():
            continue
        score = float(np.clip(np.dot(feature, template), -1.0, 1.0))
        if person_id not in scores or score > scores[person_id][0]:
            scores[person_id] = (score, person_id, name, affiliation, position, notes, thumb_id)
    ranked = sorted(scores.values(), key=lambda item: item[0], reverse=True)
    if not ranked:
        return Match(None, "empty_gallery")
    best, person_id, name, affiliation, position, notes, thumb_id = ranked[0]
    gap = (best - ranked[1][0]) if len(ranked) > 1 else None
    if best < MATCH_THRESHOLD:
        return Match(None, "low_similarity", score=round(best, 5), candidate_gap=round(gap, 5) if gap is not None else None)
    if gap is not None and gap < MATCH_MARGIN:
        return Match(None, "close_matches", score=round(best, 5), candidate_gap=round(gap, 5))
    display_title = format_display_title(affiliation, position)
    return Match(
        name=name,
        status="matched",
        position=display_title or None,
        person_id=person_id,
        affiliation=affiliation or None,
        title=position or None,
        notes=notes or None,
        score=round(best, 5),
        candidate_gap=round(gap, 5) if gap is not None else None,
        thumbnail_id=int(thumb_id) if thumb_id is not None else person_thumbs.get(person_id),
    )
