"""Accept files dropped by Windows Explorer through the standard shell message."""
import ctypes
from ctypes import wintypes
from pathlib import Path


WM_DROPFILES = 0x0233
GA_ROOT = 2


class WindowsFileDrop:
    def __init__(self, root, canvas, open_photo):
        self.root = root
        self.open_photo = open_photo
        self.windows = []
        self.shell = ctypes.windll.shell32
        self.controls = ctypes.windll.comctl32
        ancestor = ctypes.windll.user32.GetAncestor
        ancestor.argtypes = (wintypes.HWND, wintypes.UINT)
        ancestor.restype = wintypes.HWND

        callback_type = ctypes.WINFUNCTYPE(
            wintypes.LPARAM, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
            ctypes.c_size_t, ctypes.c_size_t,
        )
        self.callback = callback_type(self._handle)
        for method in (self.controls.SetWindowSubclass, self.controls.RemoveWindowSubclass):
            method.restype = wintypes.BOOL
        self.controls.SetWindowSubclass.argtypes = (wintypes.HWND, callback_type, ctypes.c_size_t, ctypes.c_size_t)
        self.controls.RemoveWindowSubclass.argtypes = (wintypes.HWND, callback_type, ctypes.c_size_t)
        self.controls.DefSubclassProc.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        self.controls.DefSubclassProc.restype = wintypes.LPARAM
        self.shell.DragAcceptFiles.argtypes = (wintypes.HWND, wintypes.BOOL)
        self.shell.DragAcceptFiles.restype = None
        self.shell.DragQueryFileW.argtypes = (wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT)
        self.shell.DragQueryFileW.restype = wintypes.UINT
        self.shell.DragFinish.argtypes = (wintypes.HANDLE,)
        self.shell.DragFinish.restype = None

        root.update_idletasks()
        root_handle = root.winfo_id()
        for window in dict.fromkeys((ancestor(root_handle, GA_ROOT) or root_handle, canvas.winfo_id())):
            if not self.controls.SetWindowSubclass(window, self.callback, 1, 0):
                self.close()
                raise OSError("윈도우 파일 끌어놓기를 시작할 수 없습니다.")
            self.windows.append(window)
            self.shell.DragAcceptFiles(window, True)

    def _handle(self, window, message, wparam, lparam, _subclass_id, _data):
        if message != WM_DROPFILES:
            return self.controls.DefSubclassProc(window, message, wparam, lparam)

        path = None
        try:
            if self.shell.DragQueryFileW(wparam, 0xFFFFFFFF, None, 0) == 1:
                size = self.shell.DragQueryFileW(wparam, 0, None, 0)
                if size:
                    name = ctypes.create_unicode_buffer(size + 1)
                    if self.shell.DragQueryFileW(wparam, 0, name, len(name)):
                        path = Path(name.value)
        finally:
            self.shell.DragFinish(wparam)
        self.root.after_idle(self.open_photo, path)
        return 0

    def close(self):
        for window in self.windows:
            self.shell.DragAcceptFiles(window, False)
            self.controls.RemoveWindowSubclass(window, self.callback, 1)
        self.windows.clear()
