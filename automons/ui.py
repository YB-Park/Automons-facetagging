from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import sys
import tkinter as tk
from tkinter import colorchooser, messagebox, ttk

from PIL import Image, ImageDraw, ImageTk

from .domain import Label, Stamp
from .imaging import (PALETTE, clamp_position, draw_overlays, export_photo,
                      label_metrics, label_rect, open_photo, place_label)
from .paths import local_path, local_roots
from .store import Store, default_db

BG = "#11191b"
PANEL = "#1c2729"
EDGE = "#344447"
TEXT = "#eef4ef"
MUTED = "#b1c2bf"
MINT = "#8df1d6"
INPUTS = {".jpg", ".jpeg", ".jpe", ".png", ".webp", ".bmp", ".heic", ".heif"}
OUTPUTS = {".jpg", ".jpeg", ".png"}
MODELS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "assets" / "models"


class LocalPicker(tk.Toplevel):
    def __init__(self, parent, directory, suggested=None):
        super().__init__(parent)
        self.title("결과 이미지 저장" if suggested else "사진 열기")
        self.geometry("580x465")
        self.minsize(460, 370)
        self.transient(parent)
        self.result = None
        self.files = OUTPUTS if suggested else INPUTS
        self.saving = suggested is not None
        roots = local_roots()
        self.root_var = tk.StringVar()
        toolbar = ttk.Frame(self, padding=12)
        toolbar.pack(fill="x")
        drive = ttk.Combobox(toolbar, width=13, state="readonly", values=[str(root) for root in roots],
                             textvariable=self.root_var)
        drive.pack(side="left")
        drive.bind("<<ComboboxSelected>>", lambda _: self.navigate(Path(self.root_var.get())))
        ttk.Button(toolbar, text="상위 폴더", command=lambda: self.navigate(self.directory.parent)).pack(side="left", padx=8)
        self.current = ttk.Label(self, padding=(12, 0, 12, 8))
        self.current.pack(fill="x")
        body = ttk.Frame(self, padding=(12, 0))
        body.pack(fill="both", expand=True)
        self.list = tk.Listbox(body, bg=PANEL, fg=TEXT, selectbackground=MINT,
                               selectforeground=BG, highlightthickness=0, exportselection=False)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.list.yview)
        self.list.configure(yscrollcommand=scroll.set)
        self.list.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.list.bind("<<ListboxSelect>>", self.select)
        self.list.bind("<Double-1>", lambda _: self.accept())
        self.list.bind("<Return>", lambda _: self.accept())
        footer = ttk.Frame(self, padding=12)
        footer.pack(fill="x")
        self.filename = ttk.Entry(footer)
        self.filename.pack(side="left", fill="x", expand=True)
        self.filename.bind("<Return>", lambda _: self.accept(use_entry=True))
        ttk.Button(footer, text="저장" if self.saving else "열기", style="Accent.TButton",
                   command=lambda: self.accept(use_entry=True)).pack(side="right", padx=(8, 0))
        self.directory = roots[0] if roots else Path("/")
        if not self.navigate(directory, quiet=True):
            self.navigate(self.directory)
        if suggested:
            self.filename.insert(0, suggested)
        self.bind("<Escape>", lambda _: self.destroy())
        self.grab_set()
        self.list.focus_set()

    def navigate(self, directory, quiet=False):
        try:
            directory = local_path(directory)
            entries = []
            with os.scandir(directory) as listing:
                for entry in listing:
                    if entry.name.startswith(".") or entry.is_symlink():
                        continue
                    try:
                        local_path(Path(entry.path))
                        folder = entry.is_dir(follow_symlinks=False)
                        if folder or Path(entry.name).suffix.lower() in self.files:
                            entries.append((folder, Path(entry.path)))
                    except (ValueError, OSError):
                        continue
        except (ValueError, OSError) as error:
            if not quiet:
                messagebox.showerror("폴더 열기", str(error), parent=self)
            return False
        self.directory = directory
        self.root_var.set(directory.anchor)
        self.current.configure(text=str(directory))
        self.items = sorted(entries, key=lambda item: (not item[0], item[1].name.casefold()))
        self.list.delete(0, "end")
        for folder, path in self.items:
            self.list.insert("end", ("폴더   " if folder else "       ") + path.name)
        return True

    def select(self, _event):
        if self.list.curselection():
            folder, path = self.items[self.list.curselection()[0]]
            if not folder:
                self.filename.delete(0, "end")
                self.filename.insert(0, path.name)

    def accept(self, use_entry=False):
        selected = self.list.curselection()
        if selected and (not use_entry or not self.filename.get().strip()):
            folder, path = self.items[selected[0]]
            if folder:
                self.navigate(path)
                return
        else:
            name = self.filename.get().strip()
            if not name:
                return
            if Path(name).name != name or name in {".", ".."} or ":" in name:
                messagebox.showerror("파일 이름", "현재 폴더에서 사용할 파일 이름을 입력해 주세요.", parent=self)
                return
            path = self.directory / name
        if self.saving and not path.suffix:
            path = path.with_suffix(".jpg")
        try:
            path = local_path(path, new_file=self.saving)
            if path.suffix.lower() not in self.files or path.is_dir():
                raise ValueError("지원되는 확장자의 사진 파일을 선택해 주세요.")
        except (ValueError, OSError) as error:
            messagebox.showerror("파일 선택", str(error), parent=self)
            return
        self.result = path
        self.destroy()


class Editor:
    def __init__(self, root, store):
        self.root, self.store = root, store
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.engine = None
        self.photo = None
        self.source = None
        try:
            self.last_folder = local_path(Path.home() / "Pictures")
        except (OSError, ValueError):
            self.last_folder = local_roots()[0]
        self.photo_id = ""
        self.labels = []
        self.active = None
        self.loading = False
        self.dirty = False
        self.adding = False
        self.drag = None
        self.pan = None
        self.scale = 1
        self.zoom = 1
        self.offset = (0, 0)
        self.shift = (0, 0)
        self.render_job = None
        self.base_key = None
        self.preview = tk.BooleanVar()
        self.save_lines = tk.BooleanVar()
        self.stamp_on = tk.BooleanVar()
        self.stamp_date = tk.StringVar()
        self.stamp_time = tk.StringVar()
        self.stamp_alignment = tk.StringVar(value="오른쪽")
        self.base_color = PALETTE["흰색"]
        self.base_size = 28
        self.status = tk.StringVar(value="이름을 넣을 사진을 열어 주세요.")
        self.make_ui()
        for variable in (self.preview, self.save_lines, self.stamp_on,
                         self.stamp_date, self.stamp_time, self.stamp_alignment):
            variable.trace_add("write", self.overlay_changed)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<Control-o>", lambda _: self.open())
        self.root.bind("<Control-s>", lambda _: self.save())
        self.root.bind("<Escape>", lambda _: self.cancel_add())
        self.schedule()

    def make_ui(self):
        root = self.root
        root.title("Automons · 사진 이름표")
        root.geometry("1180x810")
        root.minsize(940, 720)
        root.configure(bg=BG)
        root.option_add("*Font", ("Malgun Gothic" if os.name == "nt" else "DejaVu Sans", 10))
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=TEXT, bordercolor=EDGE, fieldbackground=BG,
                        darkcolor=PANEL, lightcolor=PANEL, troughcolor=PANEL, padding=3)
        style.configure("TButton", background=PANEL, padding=(10, 7))
        style.map("TButton", background=[("active", EDGE)], foreground=[("disabled", MUTED)])
        style.configure("Accent.TButton", background=MINT, foreground=BG)
        style.map("Accent.TButton", background=[("active", "#b9ffe9")],
                  foreground=[("disabled", "#5f736f")])
        style.configure("TEntry", insertcolor=TEXT, padding=4)
        style.configure("TSpinbox", insertcolor=TEXT, arrowsize=11)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)])
        style.configure("TLabelframe", padding=7)
        style.configure("TLabelframe.Label", foreground=MINT)
        style.configure("Muted.TLabel", foreground=MUTED)
        top = ttk.Frame(root, padding=(16, 10))
        top.pack(fill="x")
        ttk.Label(top, text="Automons", foreground=MINT, font=("Segoe UI", 21, "bold")).pack(side="left")
        ttk.Label(top, text="사진 이름표", style="Muted.TLabel").pack(side="left", padx=(9, 18))
        self.open_button = ttk.Button(top, text="사진 열기", command=self.open)
        self.open_button.pack(side="left")
        self.save_button = ttk.Button(top, text="결과 저장", style="Accent.TButton", command=self.save)
        self.save_button.pack(side="right")
        ttk.Button(top, text="등록 인물 관리", command=self.manage_people).pack(side="right", padx=8)
        ttk.Separator(root).pack(fill="x")

        body = ttk.Frame(root, padding=(12, 9))
        body.pack(fill="both", expand=True)
        stage = ttk.Frame(body)
        stage.pack(side="left", fill="both", expand=True)
        controls = ttk.Frame(stage)
        controls.pack(fill="x", pady=(0, 7))
        self.add_button = ttk.Button(controls, text="+ 이름표 추가", command=self.toggle_add)
        self.add_button.pack(side="left")
        ttk.Checkbutton(controls, text="저장 모습 보기", variable=self.preview).pack(side="left", padx=7)
        ttk.Button(controls, text="맞춤", command=self.fit).pack(side="right")
        ttk.Button(controls, width=2, text="+", command=lambda: self.zoom_at(1.25)).pack(side="right", padx=4)
        ttk.Button(controls, width=2, text="−", command=lambda: self.zoom_at(0.8)).pack(side="right")
        self.canvas = tk.Canvas(stage, bg="#0b1112", highlightthickness=1, highlightbackground=EDGE)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self.schedule())
        self.canvas.bind("<Button-1>", self.canvas_pick)
        self.canvas.bind("<Double-1>", self.canvas_edit)
        self.canvas.bind("<B1-Motion>", self.canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", lambda _: setattr(self, "drag", None))
        self.canvas.bind("<Button-3>", self.pan_start)
        self.canvas.bind("<B3-Motion>", self.pan_move)
        self.canvas.bind("<MouseWheel>", lambda e: self.zoom_at(1.25 if e.delta > 0 else 0.8, (e.x, e.y)))
        self.canvas.bind("<Button-4>", lambda e: self.zoom_at(1.25, (e.x, e.y)))
        self.canvas.bind("<Button-5>", lambda e: self.zoom_at(0.8, (e.x, e.y)))

        side = ttk.Frame(body, width=293)
        side.pack(side="right", fill="y", padx=(10, 0))
        side.pack_propagate(False)
        overall = ttk.LabelFrame(side, text="전체 이름표")
        overall.pack(fill="x")
        self.overall_size = self.style_controls(overall, self.apply_global_size, self.global_color)
        self.overall_size.set(self.base_size)

        selections = ttk.LabelFrame(side, text="이름표")
        selections.pack(fill="both", expand=True, pady=(7, 0))
        listing = ttk.Frame(selections)
        listing.pack(fill="both", expand=True)
        self.list = tk.Listbox(listing, height=4, bg=PANEL, fg=TEXT, selectbackground=MINT,
                               selectforeground=BG, highlightthickness=0, exportselection=False)
        self.list.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(listing, command=self.list.yview)
        scrollbar.pack(side="right", fill="y")
        self.list.configure(yscrollcommand=scrollbar.set)
        self.list.bind("<<ListboxSelect>>", self.from_list)
        self.list.bind("<Double-1>", lambda _: self.edit_label())
        self.list.bind("<Delete>", lambda _: self.remove_label())
        row = ttk.Frame(selections)
        row.pack(fill="x", pady=(4, 0))
        for caption, handler in (("이름 연결 · 수정", self.edit_label), ("제외", self.remove_label)):
            ttk.Button(row, text=caption, command=handler).pack(side="left", fill="x", expand=True, padx=2)
        self.single_size = self.style_controls(selections, self.apply_single_size, self.single_color)
        self.single_size.set(self.base_size)

        stamping = ttk.LabelFrame(side, text="촬영 날짜 · 시간")
        stamping.pack(fill="x", pady=(7, 0))
        ttk.Checkbutton(stamping, text="타임스탬프 추가", variable=self.stamp_on).pack(anchor="w")
        fields = ttk.Frame(stamping)
        fields.pack(fill="x")
        fields.columnconfigure((0, 1, 2), weight=1)
        for column, (variable, caption, width) in enumerate(
            ((self.stamp_date, "날짜 (YYYY-MM-DD)", 12), (self.stamp_time, "시간 (HH:MM)", 7))
        ):
            ttk.Label(fields, text=caption, style="Muted.TLabel").grid(row=0, column=column, sticky="w")
            ttk.Entry(fields, textvariable=variable, width=width).grid(row=1, column=column, sticky="ew", padx=(0, 4))
        ttk.Label(fields, text="위치", style="Muted.TLabel").grid(row=0, column=2, sticky="w")
        ttk.Combobox(fields, textvariable=self.stamp_alignment, values=("왼쪽", "가운데", "오른쪽"),
                     state="readonly", width=6).grid(row=1, column=2, sticky="ew")
        ttk.Checkbutton(side, text="저장할 때 연결선 포함", variable=self.save_lines).pack(anchor="w", pady=(7, 0))
        ttk.Separator(root).pack(fill="x")
        ttk.Label(root, textvariable=self.status, padding=(15, 5), style="Muted.TLabel").pack(fill="x")
        self.sync()

    def style_controls(self, parent, set_size, set_color):
        actions = ttk.Frame(parent)
        actions.pack(fill="x", pady=(4, 0))
        ttk.Label(actions, text="글자 크기").pack(side="left")
        value = tk.StringVar()
        spinner = ttk.Spinbox(actions, textvariable=value, from_=6, to=2048, width=6, increment=2,
                              command=set_size)
        spinner.pack(side="left", padx=4)
        spinner.bind("<Return>", lambda _: set_size())
        spinner.bind("<FocusOut>", lambda _: set_size())
        ttk.Button(actions, text="색상 선택…", command=lambda: self.custom_color(set_color)).pack(side="right")
        colors = ttk.Frame(parent)
        colors.pack(anchor="w", pady=(4, 0))
        for name, color in PALETTE.items():
            tk.Button(colors, bg=color, activebackground=color, fg="#ffffff" if name == "검정" else BG,
                      text=name[:1], relief="flat", width=3, cursor="hand2",
                      command=lambda shade=color: set_color(shade)).pack(side="left", padx=2)
        return value

    def custom_color(self, apply):
        _, color = colorchooser.askcolor(parent=self.root, title="이름표 색상")
        if color:
            apply(color)

    def read_size(self, variable, fallback):
        try:
            value = max(6, min(2048, int(variable.get())))
        except ValueError:
            value = fallback
        variable.set(value)
        return value

    def apply_global_size(self):
        value = self.read_size(self.overall_size, self.base_size)
        if value == self.base_size:
            return
        self.base_size = value
        for label in self.labels:
            label.size = None
        self.changed()

    def apply_single_size(self):
        if self.active:
            value = self.read_size(self.single_size, self.active.size or self.base_size)
            if value != (self.active.size or self.base_size):
                self.active.size = value
                self.changed()

    def global_color(self, color):
        self.base_color = color
        for label in self.labels:
            label.color = None
        self.changed()

    def single_color(self, color):
        if self.active:
            self.active.color = color
            self.changed()

    def open(self):
        if self.loading or not self.confirm_discard():
            return
        chooser = LocalPicker(self.root, self.last_folder)
        self.root.wait_window(chooser)
        if chooser.result:
            self.open_path(chooser.result)

    def open_path(self, path):
        self.loading = True
        self.sync()
        self.status.set("사진을 읽고 얼굴을 찾는 중…")
        references = self.store.references()
        future = self.executor.submit(self.load, path, references)
        self.root.after(50, self.poll, future, path)

    def load(self, path, references):
        photo, photo_id = open_photo(local_path(path))
        try:
            from .recognition import FaceEngine

            if self.engine is None:
                self.engine = FaceEngine(local_path(MODELS))
            return photo, photo_id, self.engine.analyze(photo, references), None
        except Exception as error:
            return photo, photo_id, [], str(error)

    def poll(self, future, path):
        if not future.done():
            self.root.after(50, self.poll, future, path)
            return
        self.loading = False
        try:
            photo, photo_id, labels, warning = future.result()
        except Exception as error:
            self.sync()
            self.status.set("사진을 열 수 없습니다.")
            messagebox.showerror("사진 열기", str(error), parent=self.root)
            return
        self.photo, self.photo_id, self.labels = photo, photo_id, labels
        self.source, self.last_folder = path, path.parent
        self.active = None
        self.base_size = max(14, min(2048, round(min(photo.size) * 0.025)))
        self.base_color = PALETTE["흰색"]
        self.overall_size.set(self.base_size)
        self.single_size.set(self.base_size)
        self.stamp_on.set(False)
        self.stamp_date.set("")
        self.stamp_time.set("")
        self.stamp_alignment.set("오른쪽")
        self.save_lines.set(False)
        self.preview.set(False)
        self.cancel_add()
        for label in self.labels:
            place_label(label, self.labels, self.photo.size, self.base_size, None)
        self.fit()
        self.dirty = bool(labels)
        self.refresh_list()
        found = sum(bool(label.name) for label in labels)
        if warning:
            self.status.set(f"자동 인식 사용 불가 · 수동으로 이름표를 넣을 수 있습니다.  {warning.splitlines()[0]}")
        else:
            self.status.set(f"{path.name}  ·  얼굴 {len(labels)}개  ·  이름 연결 {found}개")
        self.sync()

    def sync(self):
        available = self.photo is not None and not self.loading
        self.open_button.configure(state="disabled" if self.loading else "normal")
        for button in (self.add_button, self.save_button):
            button.configure(state="normal" if available else "disabled")

    def refresh_list(self):
        self.list.delete(0, "end")
        for index, label in enumerate(self.labels, 1):
            self.list.insert("end", f"{index:02d}   {label.display_name}")
            if not label.name:
                self.list.itemconfig(index - 1, foreground="#ffdd83")
        self.select_label(self.active)

    def select_label(self, label):
        self.active = label
        self.list.selection_clear(0, "end")
        if label is not None:
            index = next(i for i, item in enumerate(self.labels) if item is label)
            self.list.selection_set(index)
            self.list.see(index)
        self.single_size.set((label.size if label else None) or self.base_size)
        self.schedule()

    def from_list(self, _event):
        if self.list.curselection() and not self.loading:
            self.preview.set(False)
            self.select_label(self.labels[self.list.curselection()[0]])

    def edit_label(self):
        if self.active is None or self.loading:
            return
        label = self.active
        dialog = tk.Toplevel(self.root)
        dialog.title("이름 연결 · 수정")
        dialog.transient(self.root)
        panel = ttk.Frame(dialog, padding=15)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="이름").pack(anchor="w")
        name = ttk.Entry(panel, width=33)
        name.pack(fill="x", pady=(2, 8))
        name.insert(0, label.name)
        people = {"새 인물": None}
        if label.face_box:
            for person_id, person_name in self.store.people():
                people[f"{person_name}  ·  #{person_id}"] = person_id
            selected = tk.StringVar(value=next(
                (key for key, value in people.items() if value == label.person_id), "새 인물"
            ))
            ttk.Label(panel, text="로컬 인물").pack(anchor="w")
            choices = ttk.Combobox(panel, state="readonly", textvariable=selected, values=list(people), width=31)
            choices.pack(fill="x", pady=(2, 8))

            def select_person(_event):
                person_id = people[selected.get()]
                name.configure(state="normal")
                if person_id is not None:
                    name.delete(0, "end")
                    name.insert(0, selected.get().rsplit("  ·  #", 1)[0])
                    name.configure(state="readonly")

            choices.bind("<<ComboboxSelected>>", select_person)
            select_person(None)
            if not label.trainable:
                ttk.Label(panel, text="이 얼굴은 인식 예시를 추가할 품질 기준에 미달합니다.",
                          wraplength=285, style="Muted.TLabel").pack(anchor="w", pady=(0, 7))

        def apply(_event=None):
            value = name.get().strip()
            if not value or len(value) > 80:
                messagebox.showerror("이름", "이름을 1~80자로 입력해 주세요.", parent=dialog)
                return
            person_id = people[selected.get()] if label.face_box else None
            if person_id is not None:
                value = selected.get().rsplit("  ·  #", 1)[0]
            label.name, label.person_id = value, person_id
            dialog.destroy()
            self.refresh_list()
            self.changed()

        ttk.Button(panel, text="적용", style="Accent.TButton", command=apply).pack(anchor="e")
        dialog.bind("<Return>", apply)
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.grab_set()
        name.focus_set()
        name.selection_range(0, "end")
        self.root.wait_window(dialog)

    def remove_label(self):
        if self.active is None or self.loading:
            return
        self.labels = [item for item in self.labels if item is not self.active]
        self.active = None
        self.refresh_list()
        self.changed()

    def toggle_add(self):
        if not self.adding and self.photo is not None:
            self.preview.set(False)
            self.adding = True
            self.canvas.configure(cursor="crosshair")
            self.add_button.configure(text="추가 취소")
            self.status.set("사진에서 이름표의 기준 위치를 클릭해 주세요.")
        else:
            self.cancel_add()

    def cancel_add(self):
        self.adding = False
        self.canvas.configure(cursor="")
        self.add_button.configure(text="+ 이름표 추가")

    def canvas_pick(self, event):
        if self.photo is None or self.loading or self.preview.get():
            return
        point = self.image_point(event.x, event.y)
        x, y = point
        if not (0 <= x < self.photo.width and 0 <= y < self.photo.height):
            return
        if self.adding:
            self.cancel_add()
            label = Label((int(x), int(y)), position=(int(x), int(y)))
            self.labels.append(label)
            self.select_label(label)
            self.edit_label()
            if not label.name:
                self.remove_label()
            else:
                place_label(label, self.labels, self.photo.size, self.base_size, self.stamp())
                self.refresh_list()
            return
        for label in reversed(self.labels):
            x0, y0, x1, y1 = label_rect(label, self.photo.size, self.base_size)
            if x0 <= x <= x1 and y0 <= y <= y1:
                self.select_label(label)
                self.drag = (x - x0, y - y0)
                return
        for label in self.labels:
            if label.face_box:
                x0, y0, x1, y1 = label.face_box
                if x0 <= x <= x1 and y0 <= y <= y1:
                    self.select_label(label)
                    return
        self.select_label(None)

    def canvas_edit(self, event):
        if not self.preview.get() and self.active and not self.loading:
            self.edit_label()

    def canvas_drag(self, event):
        if not self.drag or self.active is None:
            return
        x, y = self.image_point(event.x, event.y)
        dx, dy = self.drag
        _, dimensions = label_metrics(self.active, self.photo.size, self.base_size)
        self.active.position = clamp_position((x - dx, y - dy), dimensions, self.photo.size)
        self.changed()

    def pan_start(self, event):
        self.pan = (event.x, event.y, *self.shift)

    def pan_move(self, event):
        if self.photo is not None and self.pan:
            x, y, dx, dy = self.pan
            self.shift = (dx + event.x - x, dy + event.y - y)
            self.schedule()

    def image_point(self, x, y):
        return (x - self.offset[0]) / self.scale, (y - self.offset[1]) / self.scale

    def fit(self):
        self.zoom, self.shift = 1, (0, 0)
        self.schedule()

    def zoom_at(self, multiplier, point=None):
        if self.photo is None:
            return
        point = point or (self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2)
        ratio = max(1, min(8, self.zoom * multiplier)) / self.zoom
        self.zoom *= ratio
        if self.zoom <= 1.001:
            self.fit()
            return
        center = self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2
        self.shift = tuple(anchor - midpoint - (anchor - midpoint - old) * ratio
                           for anchor, midpoint, old in zip(point, center, self.shift))
        self.schedule()

    def stamp(self, strict=False):
        if self.stamp_on.get():
            try:
                moment = datetime.strptime(f"{self.stamp_date.get().strip()} {self.stamp_time.get().strip()}",
                                           "%Y-%m-%d %H:%M")
            except ValueError:
                if strict:
                    raise ValueError("날짜와 시간을 YYYY-MM-DD 및 HH:MM 형식으로 입력해 주세요.") from None
                return None
            return Stamp(moment, self.stamp_alignment.get())
        return None

    def overlay_changed(self, variable, *_):
        if variable != str(self.preview):
            self.changed()
        else:
            self.schedule()

    def changed(self):
        self.dirty = self.photo is not None
        self.schedule()

    def schedule(self):
        if self.render_job is None:
            self.render_job = self.root.after_idle(self.redraw)

    def redraw(self):
        self.render_job = None
        vw, vh = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        if self.photo is None:
            self.canvas.delete("all")
            self.canvas.create_text(vw / 2, vh / 2 - 12, text="사진을 열어 시작하세요", fill=TEXT,
                                    font=("Segoe UI", 20, "bold"))
            self.canvas.create_text(vw / 2, vh / 2 + 24, text="JPG · PNG · WebP · BMP · HEIC / HEIF", fill=MUTED)
            return
        w, h = self.photo.size
        self.scale = max(0.001, min((vw - 10) / w, (vh - 10) / h)) * self.zoom
        limit_x = max(0, (w * self.scale - vw) / 2)
        limit_y = max(0, (h * self.scale - vh) / 2)
        self.shift = tuple(max(-limit, min(limit, value))
                           for value, limit in zip(self.shift, (limit_x, limit_y)))
        ox = round((vw - w * self.scale) / 2 + self.shift[0])
        oy = round((vh - h * self.scale) / 2 + self.shift[1])
        self.offset = (ox, oy)
        key = (self.photo, vw, vh, self.scale, ox, oy)
        if self.base_key is None or self.base_key[0] is not self.photo or self.base_key[1:] != key[1:]:
            inverse = 1 / self.scale
            mapped = self.photo.transform((vw, vh), Image.Transform.AFFINE,
                                          (inverse, 0, -ox * inverse, 0, inverse, -oy * inverse),
                                          resample=Image.Resampling.BICUBIC, fillcolor=(0, 0, 0, 0))
            self.base = Image.new("RGB", (vw, vh), "#0b1112")
            ImageDraw.Draw(self.base).rectangle((ox, oy, round(ox + w * self.scale),
                                                 round(oy + h * self.scale)), fill="#ffffff")
            self.base.paste(mapped, mask=mapped.getchannel("A"))
            self.base_key = key
        image = self.base.copy()
        editing = not self.preview.get()
        draw_overlays(image, self.labels, self.photo.size, self.base_size, self.base_color, self.stamp(),
                      lines=editing or self.save_lines.get(), editing=editing,
                      active=self.active, scale=self.scale, offset=self.offset)
        self.rendered_image = ImageTk.PhotoImage(image)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.rendered_image)

    def save(self):
        if self.photo is None or self.loading:
            return
        try:
            stamp = self.stamp(strict=True)
        except ValueError as error:
            messagebox.showerror("타임스탬프", str(error), parent=self.root)
            return
        chooser = LocalPicker(self.root, self.last_folder, self.source.stem + "_tagged.jpg")
        self.root.wait_window(chooser)
        path = chooser.result
        if path is None:
            return
        try:
            path = local_path(path, new_file=True)
            if path == self.source or (path.exists() and path.samefile(self.source)):
                raise ValueError("원본 사진과 다른 이름으로 저장해 주세요.")
            if path.exists() and not messagebox.askyesno(
                "파일 교체", f"{path.name} 파일을 교체할까요?", parent=self.root
            ):
                return
            export_photo(path, self.photo, self.labels, self.base_size, self.base_color,
                         stamp, self.save_lines.get())
        except (ValueError, OSError) as error:
            messagebox.showerror("결과 저장", str(error), parent=self.root)
            return
        try:
            count = self.store.remember(self.photo_id, self.labels)
        except sqlite3.Error as error:
            self.status.set(f"이미지 저장 완료 · {path.name} · 얼굴 DB 갱신 실패")
            messagebox.showerror("얼굴 DB", f"이미지는 저장됐습니다. 얼굴 DB는 갱신하지 못했습니다.\n{error}",
                                 parent=self.root)
            return
        self.dirty = False
        self.last_folder = path.parent
        self.status.set(f"저장 완료  ·  {path.name}  ·  로컬 얼굴 예시 {count}개 반영")

    def manage_people(self):
        if self.loading:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("등록 인물 관리")
        dialog.geometry("565x350")
        dialog.transient(self.root)
        body = ttk.Frame(dialog, padding=12)
        body.pack(fill="both", expand=True)
        body.columnconfigure((0, 1), weight=1)
        body.rowconfigure(1, weight=1)
        lists = []
        for column, title in enumerate(("등록 인물", "학습 예시 · 추가한 시각")):
            ttk.Label(body, text=title).grid(row=0, column=column, sticky="w")
            widget = tk.Listbox(body, bg=PANEL, fg=TEXT, selectbackground=MINT, selectforeground=BG,
                                exportselection=False, highlightthickness=0)
            widget.grid(row=1, column=column, sticky="nsew", padx=3)
            lists.append(widget)
        people_list, samples_list = lists
        people, samples = [], []

        def show_people():
            people[:] = self.store.people()
            people_list.delete(0, "end")
            samples_list.delete(0, "end")
            for person_id, name in people:
                people_list.insert("end", f"{name}  ·  #{person_id}")

        def show_samples(_event=None):
            samples_list.delete(0, "end")
            if people_list.curselection():
                person_id = people[people_list.curselection()[0]][0]
                samples[:] = self.store.samples(person_id)
                for sample_id, added_at in samples:
                    samples_list.insert("end", f"#{sample_id}   {added_at}")

        def delete_person():
            if people_list.curselection():
                person_id, name = people[people_list.curselection()[0]]
                if messagebox.askyesno("등록 삭제", f"{name} 님과 해당 얼굴 예시를 삭제할까요?", parent=dialog):
                    self.store.remove_person(person_id)
                    for label in self.labels:
                        if label.person_id == person_id:
                            label.person_id, label.name = None, ""
                    self.refresh_list()
                    self.changed()
                    show_people()

        def delete_sample():
            if samples_list.curselection() and messagebox.askyesno(
                "예시 삭제", "선택한 얼굴 예시를 삭제할까요?", parent=dialog
            ):
                self.store.remove_sample(samples[samples_list.curselection()[0]][0])
                show_samples()

        ttk.Button(body, text="선택 인물 삭제", command=delete_person).grid(row=2, column=0, sticky="w", pady=5)
        ttk.Button(body, text="선택 예시 삭제", command=delete_sample).grid(row=2, column=1, sticky="w", pady=5)
        people_list.bind("<<ListboxSelect>>", show_samples)
        show_people()
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.grab_set()

    def confirm_discard(self):
        return not self.dirty or messagebox.askyesno(
            "현재 사진 편집", "저장하지 않은 편집을 닫을까요?", parent=self.root
        )

    def close(self):
        if self.confirm_discard():
            self.executor.shutdown(wait=False, cancel_futures=True)
            self.store.db.close()
            self.root.destroy()


def main():
    if os.name == "nt":
        from ctypes import windll

        windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    try:
        path = local_path(default_db(), new_file=True, new_parents=True)
        store = Store(path)
    except (OSError, ValueError, sqlite3.Error) as error:
        messagebox.showerror("로컬 DB 열기", str(error), parent=root)
        root.destroy()
        return
    Editor(root, store)
    root.mainloop()
