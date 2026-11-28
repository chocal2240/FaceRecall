import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path


def install_seed(source: Path, destination: Path) -> None:
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".gallery-", delete=False) as file:
        pending = Path(file.name)
    try:
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as reader:
            with closing(sqlite3.connect(pending)) as writer:
                reader.backup(writer)
                if writer.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise ValueError("The faculty seed did not pass SQLite validation.")
                writer.execute("SELECT person_id FROM face_samples LIMIT 1").fetchone()
        try:
            os.link(pending, destination)
        except FileExistsError:
            print("Using the existing gallery.")
        else:
            print("Faculty gallery is ready.")
    finally:
        pending.unlink(missing_ok=True)


if __name__ == "__main__":
    install_seed(Path(sys.argv[1]), Path(sys.argv[2]))
