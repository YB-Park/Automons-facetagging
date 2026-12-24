import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch

from PIL import Image

from automons.domain import Label
from automons.store import Store
from automons.ui import Editor, LocalPicker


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
                self.assertIn("자동 제안 1명", editor.counts.get())
                self.assertFalse(editor.dirty)

                editor.review.new_person()
                editor.review.name.set("검토한 이름")
                editor.review.note.set("사진팀")
                editor.review.remember.set(True)
                editor.review.apply()
                self.assertTrue(label.printable)
                self.assertTrue(label.registration_requested)

                editor.remove_label()
                self.assertIn("제외 1명", editor.counts.get())
                editor.restore_history(False)
                self.assertIn("확인 1명", editor.counts.get())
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
