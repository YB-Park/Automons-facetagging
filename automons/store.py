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
        self.db = sqlite3.connect(path, timeout=0.75)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS person (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS sample (
                id INTEGER PRIMARY KEY,
                person_id INTEGER NOT NULL REFERENCES person(id) ON DELETE CASCADE,
                source_key TEXT NOT NULL UNIQUE,
                embedding BLOB NOT NULL,
                added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
        """)
        if not self._has_note():
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                if not self._has_note():
                    self.db.execute("ALTER TABLE person ADD COLUMN note TEXT NOT NULL DEFAULT ''")

    def _has_note(self):
        return any(row[1] == "note" for row in self.db.execute("PRAGMA table_info(person)"))

    def people(self):
        return self.db.execute("SELECT id, name, note FROM person ORDER BY name, note, id").fetchall()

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

    def set_note(self, person_id, note):
        with self.db:
            self.db.execute("UPDATE person SET note = ? WHERE id = ?", (note, person_id))

    def remove_sample(self, sample_id):
        with self.db:
            removed = self.db.execute(
                "DELETE FROM sample WHERE id = ? RETURNING source_key", (sample_id,)
            ).fetchone()
        return removed[0] if removed else None

    def remove_person(self, person_id):
        with self.db:
            self.db.execute("DELETE FROM person WHERE id = ?", (person_id,))

    def count_new(self, photo_id, labels):
        return sum(
            self._new_example(label, self._registered_person(self.source_key(photo_id, label)))
            for label in labels if label.registration_requested
        )

    def remember(self, photo_id: str, labels: list[Label]) -> int:
        assignments = []
        new_examples = 0
        with self.db:
            for label in labels:
                if not label.registration_requested:
                    continue
                key = self.source_key(photo_id, label)
                existing_id = self._registered_person(key)
                person_id = label.person_id
                if person_id is None:
                    person_id = self.db.execute(
                        "INSERT INTO person(name, note) VALUES (?, ?)",
                        (label.new_person_name, label.note),
                    ).lastrowid
                if self._new_example(label, existing_id):
                    self.db.execute("""
                        INSERT INTO sample(person_id, source_key, embedding) VALUES (?, ?, ?)
                        ON CONFLICT(source_key) DO UPDATE SET person_id = excluded.person_id,
                            embedding = excluded.embedding, added_at = CURRENT_TIMESTAMP
                    """, (person_id, key, label.embedding))
                    new_examples += 1
                assignments.append((label, person_id))
        for label, person_id in assignments:
            label.person_id = person_id
            label.new_person_name = None
            label.remember = False
        return new_examples

    def _registered_person(self, key):
        row = self.db.execute("SELECT person_id FROM sample WHERE source_key = ?", (key,)).fetchone()
        return row[0] if row else None

    @staticmethod
    def _new_example(label, existing_id):
        return label.person_id is None or existing_id != label.person_id

    @staticmethod
    def source_key(photo_id, label):
        return photo_id + ":" + ",".join(map(str, label.face_box))
