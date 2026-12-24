import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace


def self_test():
    from io import BytesIO

    import numpy as np
    from PIL import Image
    from pillow_heif import register_heif_opener

    from automons.recognition import FaceEngine
    from automons.ui import MODELS

    register_heif_opener(thumbnails=False)
    image = Image.new("RGB", (128, 128), color="#456878")
    with BytesIO() as buffer:
        image.save(buffer, format="HEIF")
        buffer.seek(0)
        with Image.open(buffer) as source:
            decoded = source.convert("RGB")
            if decoded.size != image.size:
                return 2
    engine = FaceEngine(MODELS)
    if engine.analyze(decoded, []):
        return 3
    if engine.recognizer.feature(np.zeros((112, 112, 3), dtype=np.uint8)).size != 128:
        return 4
    if os.name == "nt":
        import tkinter as tk

        from automons.store import Store
        from automons.ui import Editor

        with TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "smoke.sqlite3")
            root = tk.Tk()
            root.withdraw()
            editor = Editor(root, store)
            try:
                root.update()
                if not editor.canvas.winfo_exists() or editor.drop_target is None:
                    return 5
                # Send Explorer-style file-list data through the packaged drop handler,
                # then wait for the normal decoder and recognition worker to finish.
                for suffix in (".jpg", ".jfif"):
                    path = Path(temporary) / f"한글 사진 {{행사}}{suffix}"
                    image.save(path, format="JPEG")
                    data = root.tk.call("format", "%s", root.tk.call("list", str(path)))
                    if editor.drop_target.receive(SimpleNamespace(data=data)) != "copy":
                        return 6
                    deadline = monotonic() + 8
                    while monotonic() < deadline:
                        root.update()
                        if not editor.loading and editor.source == path:
                            break
                        sleep(0.02)
                    if editor.source != path or editor.photo.size != image.size:
                        return 7
            finally:
                editor.close()
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        sys.exit(self_test())
    from automons.ui import main

    main()
