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
    def test_only_retained_eligible_samples_are_stored_and_retries_are_idempotent(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "profile.sqlite3")
            known = Label((60, 60), (30, 30, 90, 90), "김하나", embedding=b"a", trainable=True)
            unnamed = Label((100, 100), (50, 50, 150, 150), embedding=b"b", trainable=True)
            weak = Label((70, 80), (50, 50, 90, 110), "이둘", embedding=b"c")
            manual = Label((200, 200), name="박셋")
            self.assertEqual(store.people(), [])
            self.assertEqual(store.remember("photo", [known, unnamed, weak, manual]), 1)
            saved = store.references()
            self.assertEqual(len(saved), 1)
            reopened = Label(known.anchor, known.face_box, "김하나", embedding=b"a", trainable=True)
            store.remember("photo", [reopened])
            self.assertEqual(store.references(), saved)
            self.assertEqual(reopened.person_id, known.person_id)
            store.remember("new photo", [known])
            self.assertEqual(len(store.references()), 2)
            new_identity = Label(known.anchor, known.face_box, "정넷", embedding=b"a", trainable=True)
            store.remember("photo", [new_identity])
            self.assertNotEqual(new_identity.person_id, known.person_id)
            store.remove_person(known.person_id)
            self.assertEqual(store.references(), [(new_identity.person_id, "정넷", b"a")])
            store.db.close()

    def test_two_people_can_share_a_name(self):
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "profile.sqlite3")
            a = Label((50, 50), (0, 0, 80, 80), "동명이인", embedding=b"a", trainable=True)
            b = Label((200, 200), (160, 160, 240, 240), "동명이인", embedding=b"b", trainable=True)
            store.remember("photo", [a, b])
            self.assertNotEqual(a.person_id, b.person_id)
            store.db.close()


class PhotoTests(unittest.TestCase):
    def test_exports_respect_line_choice_stamp_and_unknowns(self):
        photo = Image.new("RGBA", (420, 300), "#546869")
        named = Label((200, 90), (170, 50, 230, 110), "김하나", position=(300, 150))
        unnamed = Label((90, 90), (75, 65, 105, 115), position=(10, 10))
        stamp = Stamp(datetime(2026, 12, 24, 14, 35))
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary)
            source = target / "원본.png"
            photo.save(source)
            original = source.read_bytes()
            for name, lines, watermark, labels in (
                ("clean", False, None, [named]),
                ("unknown", False, None, [named, unnamed]),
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
