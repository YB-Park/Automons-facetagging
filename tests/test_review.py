from datetime import datetime
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from automons.domain import History, Label, Snapshot, Stamp
from automons.review_panel import Draft
from automons.imaging import (chip_fill, connector_segment, draw_overlays, intersection, label_rect,
                              layout_conflicts, open_photo, reflow_labels)
from automons.store import Store
from automons.ui import Editor, LocalPicker
from test_workflows import eligible


class ReviewTests(unittest.TestCase):
    def test_name_edit_removes_link_unless_alias_was_requested(self):
        draft = Draft("지우", 1, "existing", True, "사진팀")
        draft.change_name("서현")
        self.assertEqual(draft, Draft("서현"))
        alias = Draft("지우", 1, "existing", True, "사진팀", alias=True)
        alias.change_name("서현")
        self.assertEqual((alias.name, alias.person_id, alias.remember), ("서현", 1, True))

    def test_summary_counts_confirmed_pending_and_excluded_separately(self):
        people = [Label((1, 1), name=f"사람 {index}", confirmed=index < 12, excluded=index == 14)
                  for index in range(15)]
        editor = SimpleNamespace(labels=people)
        self.assertEqual(Editor.label_counts(editor), (2, 12, 1))
        self.assertEqual([label.printable for label in people].count(True), 12)

    def test_undo_redo_restores_exclusion_identity_and_position(self):
        face = eligible("김지우")
        face.person_id = 7
        face.position = (120, 200)
        face.color = "#123456"
        face.pinned = True
        state = Snapshot.capture([face], face, (22, "#ffffff"))
        history = History()
        history.record(state)
        face.excluded = True
        removed = Snapshot.capture([face], face, state.style)
        undo = history.undo(removed)
        labels, selected, style = undo.restore()
        self.assertIs(labels[0], selected)
        self.assertFalse(selected.excluded)
        self.assertEqual((selected.person_id, selected.position, selected.color), (7, (120, 200), "#123456"))
        self.assertIs(selected.embedding, face.embedding)
        redo = history.redo(Snapshot.capture(labels, selected, style))
        self.assertTrue(redo.labels[0].excluded)

    def test_deleted_examples_are_not_recreated_until_explicitly_requested(self):
        root = self.enterContext(TemporaryDirectory())
        store = Store(Path(root) / "faces.sqlite3")
        self.addCleanup(store.db.close)
        face = eligible("김지우")
        other = eligible("다른 사진")
        store.remember("now", [face])
        store.remember("earlier", [other])
        face.remember = True
        history = History()
        history.record(Snapshot.capture([face], face, ()))
        editor = SimpleNamespace(labels=[face], photo_id="now", history=history,
                                 refresh_list=Mock(), changed=Mock(), review=Mock())
        unrelated = store.remove_sample(store.samples(other.person_id)[0][0])
        Editor.sample_deleted(editor, unrelated)
        self.assertTrue(face.remember)
        removed = store.remove_sample(store.samples(face.person_id)[0][0])
        Editor.sample_deleted(editor, removed)
        self.assertFalse(face.remember)
        self.assertEqual(face.name, "김지우")
        self.assertFalse(history.past[0].labels[0].remember)
        self.assertEqual(store.remember("now", [face]), 0)
        self.assertEqual(store.samples(face.person_id), [])
        face.remember = True
        self.assertEqual(store.remember("now", [face]), 1)
        self.assertEqual(store.remember("now", [face]), 0)
        self.assertEqual(len(store.samples(face.person_id)), 1)

    def test_locked_db_keeps_previous_draft_and_allows_retry(self):
        root = Mock()
        previous = object()
        fake = SimpleNamespace(photo=previous, dirty=True, root=root, loading=False,
                               store=Mock(), sync=Mock(), status=Mock(), executor=Mock(), load=Mock(),
                               poll=Mock(), open_failed=Mock())
        fake.store.references.side_effect = [sqlite3.OperationalError("locked"), []]
        with patch("automons.ui.messagebox.askyesno", return_value=False):
            Editor.open_path(fake, Path("new.png"))
        self.assertFalse(fake.loading)
        fake.sync.assert_called_once()
        self.assertIs(fake.photo, previous)
        self.assertTrue(fake.dirty)
        fake.executor.submit.assert_not_called()
        Editor.open_path(fake, Path("new.png"))
        self.assertTrue(fake.loading)
        fake.executor.submit.assert_called_once_with(fake.load, Path("new.png"), [])

    def test_without_db_opens_with_empty_references_and_saves_only_image(self):
        fake = SimpleNamespace(photo=Image.new("RGBA", (80, 80)), dirty=True, root=Mock(), loading=False,
                               store=Mock(), sync=Mock(), status=Mock(), executor=Mock(),
                               load=Mock(), poll=Mock(), labels=[], base_size=15, base_color="#ffffff",
                               save_lines=Mock(), mark_saved=Mock(), refresh_list=Mock(),
                               photo_id="photo", preview=Mock(**{"get.return_value": False}))
        fake.store.references.side_effect = sqlite3.OperationalError("locked")
        with patch("automons.ui.messagebox.askyesno", return_value=True):
            Editor.open_path(fake, Path("new.png"))
        self.assertEqual(fake.root.after.call_args.args[-2:], (False, []))
        with TemporaryDirectory() as temporary:
            destination = Path(temporary) / "result.png"
            fake.source = Path(temporary) / "source.png"
            fake.save_lines.get.return_value = False
            Editor.save_to(fake, destination, None, False)
            self.assertTrue(destination.exists())
            fake.store.remember.assert_not_called()
            self.assertIn(str(destination), fake.status.set.call_args.args[0])

    def test_timestamp_only_and_cancelled_save(self):
        editor = SimpleNamespace(photo=Image.new("RGBA", (100, 100)), loading=False, root=Mock(),
                                 source=Path("source.png"), last_folder=Path("."), use_db=True,
                                 store=Mock(), labels=[Label((25, 25))], base_size=15, save_to=Mock(),
                                 preview=Mock(**{"get.return_value": True}), preview_no_db=False)
        with patch("automons.ui.LocalPicker") as picker:
            editor.preview_summary = Mock(return_value=(None, "", 1, 0, 0, 0))
            Editor.save_preview_copy(editor)
            picker.assert_not_called()
            editor.preview_summary.return_value = (Stamp(datetime(2026, 12, 24, 16, 30)), "", 1, 0, 0, 0)
            picker.return_value.result = None
            Editor.save_preview_copy(editor)
            editor.save_to.assert_not_called()
            picker.return_value.result = Path("timestamp-only.png")
            Editor.save_preview_copy(editor)
            editor.save_to.assert_called_once()
            editor.store.remember.assert_not_called()

    def test_export_failure_does_not_update_db(self):
        with TemporaryDirectory() as temporary:
            target = Path(temporary)
            editor = SimpleNamespace(source=target / "source.png", photo=object(), labels=[eligible("나")],
                                     base_size=20, base_color="#ffffff", save_lines=Mock(), root=Mock(), store=Mock())
            with patch("automons.ui.export_photo", side_effect=OSError("disk full")), patch(
                "automons.ui.messagebox.showerror"
            ) as error:
                Editor.save_to(editor, target / "result.png", None, True)
            error.assert_called_once()
            editor.store.remember.assert_not_called()

    def test_save_picker_navigates_folder_and_handles_file_selection(self):
        with TemporaryDirectory() as temporary:
            parent = Path(temporary)
            folder = parent / "child"
            folder.mkdir()
            existing = parent / "existing.png"
            existing.touch()
            target = "입력한 이름.png"
            picker = SimpleNamespace(directory=parent, list=Mock(), filename=Mock(), navigate=Mock(),
                                     items=[(True, folder), (False, existing)], saving=True,
                                     files={".png"}, result=None, destroy=Mock(), accept_button=Mock())
            picker.filename.get.return_value = target
            picker.list.curselection.return_value = (0,)
            LocalPicker.accept(picker, use_entry=True)
            picker.navigate.assert_called_once_with(folder)
            self.assertIsNone(picker.result)
            picker.filename.delete.assert_not_called()
            picker.list.curselection.return_value = (1,)
            LocalPicker.select(picker, None)
            picker.filename.insert.assert_called_once_with(0, existing.name)
            picker.filename.get.return_value = existing.name
            LocalPicker.accept(picker, use_entry=True)
            self.assertEqual(picker.result, existing)

    def test_jfif_decodes_and_dropped_photo_respects_unsaved_edits(self):
        with TemporaryDirectory() as directory:
            photo = Path(directory) / "사진 파일.JFIF"
            Image.new("RGB", (128, 90), "#cda792").save(photo, format="JPEG")
            self.assertEqual(open_photo(photo)[0].size, (128, 90))
            picker = SimpleNamespace(root=Mock(), confirm_discard=Mock(side_effect=[False, True]),
                                     open_path=Mock())
            Editor.open_selected_photo(picker, photo)
            picker.open_path.assert_not_called()
            Editor.open_selected_photo(picker, photo)
            picker.open_path.assert_called_once_with(photo)

    def test_connector_begins_at_face_boundary_and_skips_face_overlap(self):
        face = Label((100, 100), (80, 70, 120, 130), "얼굴", confirmed=True)
        self.assertEqual(connector_segment(face, (150, 90, 170, 110)), ((120, 100), (150, 100)))
        self.assertEqual(connector_segment(face, (90, 150, 110, 170)), ((100, 130), (100, 150)))
        self.assertEqual(connector_segment(face, (140, 160, 160, 180)), ((120, 130), (140, 160)))
        self.assertIsNone(connector_segment(face, (105, 108, 145, 140)))
        self.assertEqual(connector_segment(Label((40, 40)), (50, 35, 75, 60)),
                         ((40, 40), (50, 40)))

        face.position = (175, 92)
        with_line = Image.new("RGB", (320, 220), "grey")
        without_line = with_line.copy()
        draw_overlays(with_line, [face], with_line.size, 14, "#ffffff", lines=True)
        draw_overlays(without_line, [face], without_line.size, 14, "#ffffff")
        self.assertEqual(with_line.crop((81, 71, 119, 129)).tobytes(),
                         without_line.crop((81, 71, 119, 129)).tobytes())
        self.assertNotEqual(with_line.crop((122, 85, 170, 105)).tobytes(),
                            without_line.crop((122, 85, 170, 105)).tobytes())

    def test_reflow_respects_pinning_and_counts_exact_overlaps(self):
        size = (4000, 3000)
        labels = []
        for row in range(2):
            for column in range(10):
                x, y = 380 + column * 360, 1050 + row * 480
                labels.append(Label((x, y), (x - 110, y - 130, x + 110, y + 130), "김하늘", confirmed=True))
        reflow_labels(labels, size, 75, None)
        labels[0].pinned = True
        labels[0].position = (250, 100)
        labels[1].excluded = True
        labels[2].position = (300, 110)
        labels[3].position = labels[1].face_box[:2]
        rects = [label_rect(label, size, 125) for label in labels if label.printable]
        names = sum(bool(intersection(a, b)) for i, a in enumerate(rects) for b in rects[i + 1:])
        faces = sum(bool(intersection(rect, label.face_box)) for rect in rects for label in labels)
        before = layout_conflicts(labels, size, 125, None, output_only=True)
        self.assertGreater(names, 0)
        self.assertEqual(len(before), names + faces)
        reflow_labels(labels, size, 125, None)
        self.assertEqual(labels[0].position, (250, 100))
        self.assertLess(len(layout_conflicts(labels, size, 125, None, output_only=True)), len(before))
        self.assertEqual(chip_fill("#000000"), chip_fill("#141820"))
