import os
from pathlib import Path
import sqlite3

from .domain import Label


def default_db() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    return base / "AutomonsFacetagging" / "faces.sqlite3"


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS person (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sample (
                id INTEGER PRIMARY KEY,
                person_id INTEGER NOT NULL REFERENCES person(id) ON DELETE CASCADE,
                source_key TEXT NOT NULL UNIQUE,
                embedding BLOB NOT NULL,
                added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
        """)

    def people(self):
        return self.db.execute("SELECT id, name FROM person ORDER BY name, id").fetchall()

    def references(self):
        return self.db.execute("""
            SELECT person.id, person.name, sample.embedding
            FROM sample JOIN person ON person.id = sample.person_id
            ORDER BY person.id, sample.id
        """).fetchall()

    def samples(self, person_id):
        return self.db.execute("""
            SELECT id, datetime(added_at, 'localtime')
            FROM sample WHERE person_id = ? ORDER BY added_at DESC, id DESC
        """, (person_id,)).fetchall()

    def remove_sample(self, sample_id):
        with self.db:
            self.db.execute("DELETE FROM sample WHERE id = ?", (sample_id,))

    def remove_person(self, person_id):
        with self.db:
            self.db.execute("DELETE FROM person WHERE id = ?", (person_id,))

    def remember(self, photo_id: str, labels: list[Label]) -> int:
        assignments = []
        with self.db:
            for label in labels:
                if not (label.name and label.face_box and label.embedding and label.trainable):
                    continue
                person_id = label.person_id
                if person_id is None:
                    old = self.db.execute("""
                        SELECT sample.person_id FROM sample
                        JOIN person ON person.id = sample.person_id
                        WHERE source_key = ? AND name = ?
                    """, (self._source_key(photo_id, label), label.name)).fetchone()
                    person_id = old[0] if old else self.db.execute(
                        "INSERT INTO person(name) VALUES (?)", (label.name,)
                    ).lastrowid
                self.db.execute("""
                    INSERT INTO sample(person_id, source_key, embedding) VALUES (?, ?, ?)
                    ON CONFLICT(source_key) DO UPDATE SET
                        person_id = excluded.person_id, embedding = excluded.embedding
                """, (person_id, self._source_key(photo_id, label), label.embedding))
                assignments.append((label, person_id))
        for label, person_id in assignments:
            label.person_id = person_id
        return len(assignments)

    @staticmethod
    def _source_key(photo_id, label):
        return photo_id + ":" + ",".join(map(str, label.face_box))
