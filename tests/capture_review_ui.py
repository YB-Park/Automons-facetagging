"""Capture the #8 review screens with a synthetic group-photo fixture."""
from concurrent.futures import Future
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import tkinter as tk

from PIL import Image, ImageDraw, ImageGrab

from automons.domain import Label
from automons.store import Store
from automons.ui import Editor


def sample():
    photo = Image.new("RGBA", (1200, 800), "#98a79f")
    draw = ImageDraw.Draw(photo)
    for y in range(photo.height):
        tone = int(125 + y / 19)
        draw.line((0, y, 1200, y), fill=(tone, tone + 12, tone + 7))
    labels = []
    for row in range(3):
        for col in range(5):
            index = row * 5 + col
            x, y = 129 + col * 231, 163 + row * 213
            draw.rounded_rectangle((x - 70, y + 28, x + 70, y + 132), radius=42,
                                   fill=("#344653", "#664c48", "#4c5f48", "#47516b", "#685f4c")[col])
            draw.ellipse((x - 42, y - 56, x + 42, y + 50), fill=("#d8aa87", "#c89170", "#e1b493")[row])
            draw.pieslice((x - 42, y - 61, x + 42, y + 24), 180, 360, fill="#322c2b")
            for dx in (-15, 15):
                draw.ellipse((x + dx - 2, y - 5, x + dx + 2, y - 1), fill="#30292b")
            draw.arc((x - 12, y + 14, x + 12, y + 30), 10, 170, fill="#7a4f49", width=2)
            labels.append(Label((x, y), (x - 42, y - 59, x + 42, y + 51),
                                ("지우", "서현", "민준", "예린", "도윤")[col],
                                person_id=col + 1, trainable=True, embedding=bytes(512),
                                confirmed=index < 12, excluded=index == 14))
    return photo, labels


def main(out):
    destination = Path(out)
    destination.mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    with TemporaryDirectory() as temporary:
        editor = Editor(root, Store(Path(temporary) / "review.sqlite3"))
        root.geometry("1100x740+30+30")
        root.update()

        def shot(name):
            root.update()
            x, y = root.winfo_rootx(), root.winfo_rooty()
            ImageGrab.grab((x, y, x + root.winfo_width(), y + root.winfo_height())).save(destination / f"{name}.png")

        shot("01-start")
        photo, labels = sample()
        completed = Future()
        completed.set_result((photo, "fixture", labels, None))
        people = [(i + 1, name, "사진팀" if i == 0 else "") for i, name in
                  enumerate(("지우", "서현", "민준", "예린", "도윤"))]
        editor.poll(completed, Path(temporary) / "모임.jpg", True, people)
        editor.select_label(labels[12])
        shot("02-review")
        if hasattr(editor, "show_tab"):
            editor.show_tab("style")
        else:
            stage_controls = editor.add_button.master
            next(w for w in stage_controls.winfo_children()
                 if hasattr(w, "invoke") and w.cget("text") == "글자·촬영 시각").invoke()
        shot("03-style")
        if hasattr(editor, "show_tab"):
            editor.save()
        else:
            editor.preview.set(True)
        shot("04-preview")
        editor.executor.shutdown(wait=False, cancel_futures=True)
        editor.store.db.close()
        root.destroy()


if __name__ == "__main__":
    main(sys.argv[1])
