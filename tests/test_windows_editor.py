import ctypes
from ctypes import wintypes
import os
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch

from PIL import Image

from automons.domain import Label
from automons.store import Store
from automons.ui import Editor, LocalPicker
from automons.windows_drop import WM_DROPFILES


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


    def test_native_explorer_drop_on_photo_canvas(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            photo = folder / "한글 사진.jfif"
            Image.new("RGB", (100, 80)).save(photo, format="JPEG")
            store = Store(folder / "faces.sqlite3")
            root = tk.Tk()
            try:
                editor = Editor(root, store)
                root.update()
                self.assertIsNotNone(editor.drop_target)
                data = pack("<IllII", 20, 0, 0, 0, 1) + (str(photo) + "\0\0").encode("utf-16-le")
                kernel = ctypes.windll.kernel32
                kernel.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
                kernel.GlobalAlloc.restype = wintypes.HGLOBAL
                kernel.GlobalLock.argtypes = (wintypes.HGLOBAL,)
                kernel.GlobalLock.restype = ctypes.c_void_p
                kernel.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
                drop = kernel.GlobalAlloc(0x0042, len(data))
                self.assertTrue(drop)
                buffer = kernel.GlobalLock(drop)
                self.assertTrue(buffer)
                ctypes.memmove(buffer, data, len(data))
                kernel.GlobalUnlock(drop)

                send = ctypes.windll.user32.SendMessageW
                send.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
                send.restype = wintypes.LPARAM
                with patch.object(editor, "open_path") as request:
                    send(editor.canvas.winfo_id(), WM_DROPFILES, drop, 0)
                    root.update()
                    request.assert_called_once_with(photo)
            finally:
                if "editor" in locals():
                    editor.close()
                else:
                    store.db.close()
                    root.destroy()
