from datetime import datetime
import os
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageChops

from automons.domain import Label, Stamp
from automons.imaging import export_photo, intersection, label_rect, open_photo, place_label
from automons.paths import local_path
from automons.recognition import best_match, unit_vector
from automons.store import Store


class StoreTests(unittest.TestCase):
    def test_only_requested_confirmed_eligible_samples_are_stored(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "profile.sqlite3")
            self.addCleanup(store.db.close)
            known = eligible("김하나")
            unreviewed = eligible("자동 제안", box=(100, 100, 170, 170))
            unreviewed.confirmed = False
            display_only = eligible("표시만", box=(180, 100, 230, 170))
            display_only.remember = False
            excluded = eligible("제외", box=(235, 100, 280, 170))
            excluded.excluded = True
            weak = eligible("품질 미달", box=(290, 100, 330, 170))
            weak.trainable = False
            manual = Label((200, 200), name="수동", confirmed=True, remember=True)
            labels = [known, unreviewed, display_only, excluded, weak, manual]
            self.assertEqual(store.people(), [])
            self.assertEqual(store.count_new("photo", labels), 1)
            self.assertEqual(store.remember("photo", labels), 1)
            saved = [(known.person_id, "김하나", b"a")]
            self.assertEqual(store.references(), saved)
            known.remember = True
            self.assertEqual(store.count_new("photo", [known]), 0)
            self.assertEqual(store.remember("photo", [known]), 0)
            self.assertEqual(store.references(), saved)
            known.name, known.remember = "이 사진의 별칭", True
            store.remember("other", [known])
            self.assertEqual(store.people(), [(known.person_id, "김하나", "")])

    def test_explicit_new_person_with_same_face_and_name_uses_new_id(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "profile.sqlite3")
            self.addCleanup(store.db.close)
            known = eligible("동명이인")
            self.assertEqual(store.remember("photo", [known]), 1)
            same = eligible("동명이인")
            same.note = "사진팀"
            self.assertEqual(store.remember("photo", [same]), 1)
            self.assertNotEqual(known.person_id, same.person_id)
            self.assertEqual(store.people(), [(known.person_id, "동명이인", ""),
                                              (same.person_id, "동명이인", "사진팀")])
            self.assertEqual(store.references(), [(same.person_id, "동명이인", b"a")])

    def test_open_existing_db_adds_note_without_losing_profiles(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "profile.sqlite3"
            with sqlite3.connect(path) as old:
                old.execute("CREATE TABLE person (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL)")
                old.execute("INSERT INTO person(name) VALUES ('기존 인물')")
            old.close()
            store = Store(path)
            self.addCleanup(store.db.close)
            self.assertEqual(store.people(), [(1, "기존 인물", "")])
            store.set_note(1, "운영팀")
            self.assertEqual(store.people(), [(1, "기존 인물", "운영팀")])


def eligible(name, box=(30, 30, 90, 90)):
    return Label((60, 60), box, name, embedding=b"a", trainable=True,
                 confirmed=True, remember=True, new_person_name=name)


class PhotoTests(unittest.TestCase):
    def test_exports_respect_line_choice_stamp_and_unknowns(self):
        photo = Image.new("RGBA", (420, 300), "#546869")
        named = Label((200, 90), (170, 50, 230, 110), "김하나", position=(300, 150), confirmed=True)
        unnamed = Label((90, 90), (75, 65, 105, 115), position=(10, 10))
        stamp = Stamp(datetime(2026, 12, 24, 14, 35))
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary)
            source = target / "원본.png"
            photo.save(source)
            original = source.read_bytes()
            unreviewed = Label((75, 120), name="자동 제안", position=(10, 40))
            excluded = Label((80, 180), name="제외", position=(20, 90), confirmed=True, excluded=True)
            for name, lines, watermark, labels in (
                ("clean", False, None, [named]),
                ("unknown", False, None, [named, unnamed, unreviewed, excluded]),
                ("marked", True, stamp, [named, unnamed]),
            ):
                export_photo(target / f"{name}.png", photo, labels, 24, "#ffffff", watermark, lines)
            self.assertEqual(original, source.read_bytes())
            with Image.open(target / "clean.png") as clean, Image.open(target / "unknown.png") as unknown:
                self.assertIsNone(ImageChops.difference(clean, unknown).getbbox())
                with Image.open(target / "marked.png") as marked:
                    difference = ImageChops.difference(clean, marked).getbbox()
                    self.assertIsNotNone(difference)
                    self.assertLess(difference[1], 120)
                    self.assertGreater(difference[3], 270)

    def test_initial_placement_avoids_existing_label_and_clamps_large_text(self):
        a = Label((240, 155), (214, 120, 266, 191), "첫 번째", position=(210, 204))
        b = Label((220, 155), (194, 120, 246, 191), "두 번째")
        place_label(b, [a, b], (500, 400), 20, None)
        self.assertEqual(intersection(label_rect(a, (500, 400), 20),
                                      label_rect(b, (500, 400), 20)), 0)
        b.position, b.size = (10000, -300), 2000
        x0, y0, x1, y1 = label_rect(b, (500, 400), 20)
        self.assertTrue(0 <= x0 < x1 <= 500 and 0 <= y0 < y1 <= 400)

    def test_photo_formats_and_exif_orientation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for extension in (".jpg", ".png", ".webp", ".bmp"):
                path = root / ("사진" + extension)
                Image.new("RGB", (30, 18), "red").save(path)
                decoded, photo_id = open_photo(path)
                self.assertEqual(decoded.size, (30, 18))
                self.assertEqual(len(photo_id), 64)
            exif = Image.Exif()
            exif[274] = 6
            path = root / "회전.jpg"
            Image.new("RGB", (30, 18)).save(path, exif=exif)
            self.assertEqual(open_photo(path)[0].size, (18, 30))

    def test_input_path_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            local_path(root / "fresh.png", new_file=True)
            self.assertRaises(FileNotFoundError, local_path, root / "missing.png")
            if os.name != "nt":
                (root / "alias").symlink_to(root, target_is_directory=True)
                with self.assertRaises(ValueError):
                    local_path(root / "alias" / "fresh.png", new_file=True)


class MatchingTests(unittest.TestCase):
    def test_unknown_and_ambiguous_matches(self):
        first, second = np.eye(128, dtype="<f4")[:2]
        one = (1, "김하나", first.tobytes())
        two = (2, "이둘", second.tobytes())
        self.assertEqual(best_match(first, [one, two]), (1, "김하나"))
        self.assertEqual(best_match(unit_vector(first + second), [one, two]), (None, ""))
        self.assertEqual(best_match(second, [one]), (None, ""))
        self.assertEqual(best_match(first, [one, one]), (1, "김하나"))


if __name__ == "__main__":
    unittest.main()
