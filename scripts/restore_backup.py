"""Validate a backup and copy it into a NEW data directory (never overwrite live data)."""
import argparse
from pathlib import Path
import sqlite3
from contextlib import closing


def restore(source: Path, destination: Path):
    if not source.is_file():
        raise ValueError("Backup file does not exist")
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / "facerecall.sqlite3"
    if target.exists():
        raise ValueError("Choose a new data directory; existing databases are preserved")
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as original:
        if original.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Backup failed integrity check")
        if original.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise ValueError("Unsupported backup schema")
        original.execute("SELECT id,name,notes,person_key,created_at,updated_at FROM people LIMIT 0")
        original.execute("SELECT id,person_id,image_hash,model_id,embedding,thumbnail,created_at FROM samples LIMIT 0")
        if original.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Backup has broken relationships")
        with closing(sqlite3.connect(target)) as output:
            original.backup(output)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    parser.add_argument("new_data_directory", type=Path)
    args = parser.parse_args()
    print(restore(args.backup, args.new_data_directory))
