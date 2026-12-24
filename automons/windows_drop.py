"""Queue local file drops after the Explorer OLE callback has returned."""
from pathlib import Path
import tkinter as tk


class WindowsFileDrop:
    def __init__(self, root, targets, open_photo):
        from tkinterdnd2 import TkinterDnD

        self.root = root
        self.open_photo = open_photo
        self.targets = []
        self.scheduled = None
        TkinterDnD.require(root)
        try:
            for target in targets:
                # Accept existing filesystem paths from Explorer.
                target.drop_target_register("CF_HDROP")
                self.targets.append(target)
                target.dnd_bind("<<Drop>>", self.receive)
        except tk.TclError:
            self.close()
            raise

    def receive(self, event):
        from tkinterdnd2 import COPY, REFUSE_DROP

        if self.scheduled is not None or self.root.grab_current() is not None:
            return REFUSE_DROP
        try:
            paths = self.root.tk.splitlist(event.data)
        except tk.TclError:
            return REFUSE_DROP

        path = Path(paths[0]) if len(paths) == 1 and paths[0] else None
        # Leave the OLE callback before opening dialogs or altering the editor's layout.
        self.scheduled = self.root.after(0, self.deliver, path)
        return COPY if path is not None else REFUSE_DROP

    def deliver(self, path):
        self.scheduled = None
        self.open_photo(path)

    def close(self):
        if self.scheduled is not None:
            self.root.after_cancel(self.scheduled)
            self.scheduled = None
        for target in self.targets:
            target.unbind("<<Drop>>")
            target.drop_target_unregister()
        self.targets.clear()
