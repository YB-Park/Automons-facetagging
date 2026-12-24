from concurrent.futures import Future
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import tkinter as tk
import unittest
from unittest.mock import patch

from PIL import Image

from automons.domain import Label
from automons.store import Store
from automons.ui import Editor, LocalPicker
from automons import __version__


@unittest.skipUnless(os.name == "nt", "Windows GUI integration")
class WindowsEditorTests(unittest.TestCase):
    def test_review_folder_picker_and_small_window(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder / "child").mkdir()
            store = Store(folder / "faces.sqlite3")
            root = tk.Tk()
            try:
                editor = Editor(root, store)
                editor.photo = Image.new("RGBA", (640, 480), "#33495c")
                editor.source, editor.photo_id = folder / "source.png", "photo"
                label = Label((210, 150), (165, 94, 255, 206), "자동 제안", trainable=True,
                              embedding=bytes(512), position=(200, 225))
                editor.labels = [label]
                editor.active = label
                editor.mark_saved()
                editor.refresh_list()
                editor.sync()
                root.geometry("720x460")
                root.update()
                self.assertIsNotNone(editor.review.thumbnail_image)
                self.assertIn("남은 얼굴 1명", editor.counts.get())
                self.assertFalse(editor.dirty)

                editor.review.new_person()
                editor.review.name.set("검토한 이름")
                editor.review.note.set("사진팀")
                editor.review.remember.set(True)
                editor.review.apply()
                self.assertTrue(label.printable)
                self.assertTrue(label.registration_requested)

                editor.remove_label()
                self.assertTrue(editor.active.excluded)
                editor.restore_history(False)
                self.assertIn("사진에 1명 표시", editor.counts.get())
                self.assertEqual(editor.active.face_box, label.face_box)
                self.assertTrue(editor.active.registration_requested)
                output = folder / "checked.png"
                editor.save_to(output, None, True)
                self.assertTrue(output.exists())
                self.assertEqual(store.people(), [(1, "검토한 이름", "사진팀")])

                dialog = LocalPicker(root, folder, "사진_tagged.jpg")
                dialog.list.selection_set(0)
                dialog.select(None)
                self.assertEqual(dialog.accept_button.cget("text"), "열기")
                dialog.accept(use_entry=True)
                self.assertEqual(dialog.directory, folder / "child")
                self.assertEqual(dialog.filename.get(), "사진_tagged.jpg")
                dialog.destroy()
            finally:
                if "editor" in locals():
                    with patch.object(editor, "confirm_discard", return_value=True):
                        editor.close()
                else:
                    store.db.close()
                    root.destroy()


    def test_registered_file_drop_opens_jpg_and_jfif(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            store = Store(folder / "faces.sqlite3")
            root = tk.Tk()
            editor = Editor(root, store)
            try:
                root.update()
                self.assertIn(f"v{__version__}", root.title())
                self.assertIsNotNone(editor.drop_target)
                self.assertTrue(root.tk.call("package", "present", "tkdnd"))
                types = root.tk.splitlist(root.tk.call("tkdnd::platform_specific_types", "DND_Files"))
                self.assertIn("CF_HDROP", types)
                self.assertTrue(editor.canvas.dnd_bind("<<Drop>>"))
                with patch.object(editor, "open_path") as request:
                    for extension in (".jpg", ".jfif"):
                        photo = folder / f"한글 사진 {{행사}}{extension}"
                        Image.new("RGB", (100, 80)).save(photo, format="JPEG")
                        data = root.tk.call("format", "%s", root.tk.call("list", str(photo)))
                        self.assertEqual(editor.drop_target.receive(SimpleNamespace(data=data)), "copy")
                        request.assert_not_called()
                        root.update()
                        request.assert_called_once_with(photo)
                        request.reset_mock()
            finally:
                editor.close()


    def test_workspace_modes_and_drafts_at_small_sizes(self):
        for width, height, scaling in ((1180, 810, 1.0), (1366, 768, 1.25),
                                       (1366, 768, 1.5), (720, 460, 1.0), (640, 420, 1.0)):
            with self.subTest(size=(width, height), scale=scaling), TemporaryDirectory() as temporary:
                store = Store(Path(temporary) / "faces.sqlite3")
                root = tk.Tk()
                root.tk.call("tk", "scaling", scaling * 96 / 72)
                editor = Editor(root, store)
                try:
                    root.geometry(f"{width}x{height}")
                    root.update()
                    self.assertTrue(editor.open_button.winfo_ismapped())
                    self.assertFalse(editor.review.name_entry.winfo_viewable())
                    self.assertFalse(editor.save_button.winfo_viewable())
                    self.assertFalse(editor.conflict_button.winfo_viewable())

                    labels = [Label((50 + i * 40, 160), (30 + i * 40, 125, 70 + i * 40, 190),
                                    "지우", person_id=7, trainable=True, embedding=bytes(512))
                              for i in range(5)]
                    pending = Future()
                    pending.set_result((Image.new("RGBA", (640, 440), "#33495c"), "photo", labels, None))
                    editor.poll(pending, Path(temporary) / "모임.jpg", True, [(7, "지우", "사진팀")])
                    root.update()
                    self.assertIs(editor.active, labels[0])
                    self.assertTrue(editor.review.name_entry.winfo_ismapped())
                    self.assertTrue(editor.review.confirm.winfo_ismapped())
                    entry_bottom = editor.review.name_entry.winfo_rooty() + editor.review.name_entry.winfo_height()
                    apply_top = editor.review.confirm.winfo_rooty()
                    self.assertLessEqual(entry_bottom, apply_top)
                    self.assertLessEqual(apply_top - entry_bottom, 20)
                    self.assertLessEqual(editor.review.confirm.winfo_rooty() + editor.review.confirm.winfo_height(),
                                         root.winfo_rooty() + root.winfo_height())
                    self.assertFalse(editor.review.options.winfo_ismapped())
                    self.assertFalse(editor.stamp_fields.winfo_ismapped())
                    for _ in range(4):
                        editor.review.apply()
                        root.update()
                        self.assertFalse(editor.review.options.winfo_ismapped())
                    self.assertIs(editor.active, labels[4])
                    self.assertEqual(editor.review.confirm.cget("text"), "이름 적용")
                    editor.review.name.set("서현")
                    root.update()
                    self.assertTrue(editor.review.name_pending.winfo_viewable())
                    self.assertEqual(labels[4].name, "지우")
                    self.assertIsNone(editor.review.draft.person_id)
                    editor.show_tab("style")
                    editor.toggle_pin()
                    editor.select_label(labels[0])
                    editor.select_label(labels[4])
                    editor.show_tab("review")
                    root.update()
                    self.assertEqual(editor.review.name.get(), "서현")
                    editor.zoom = 1.2
                    editor.save()
                    root.update()
                    self.assertTrue(editor.save_button.winfo_ismapped())
                    self.assertIn("사진에 이름 4개", editor.summary_text.get())
                    self.assertFalse(editor.review.name_entry.winfo_viewable())
                    editor.exit_preview()
                    root.update()
                    self.assertEqual(editor.review.name.get(), "서현")
                    self.assertAlmostEqual(editor.zoom, 1.2)
                    editor.review.confirm.invoke()
                    root.update()
                    self.assertEqual(labels[4].name, "서현")
                    self.assertFalse(editor.review.name_pending.winfo_viewable())
                    self.assertIsNone(labels[4].person_id)
                    self.assertFalse(labels[4].registration_requested)
                    self.assertEqual(editor.label_counts(), (0, 5, 0))
                finally:
                    with patch.object(editor, "confirm_discard", return_value=True):
                        editor.close()
