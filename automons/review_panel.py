import tkinter as tk
from tkinter import ttk

from PIL import ImageTk


class ReviewPanel:
    def __init__(self, parent, editor, panel_color, text_color, accent_color, background_color):
        self.editor = editor
        self.label = None
        self.people = []
        self.use_db = True
        self.matches = []
        self.mode = "display"
        self.person_id = None
        self.name = tk.StringVar()
        self.search = tk.StringVar()
        self.note = tk.StringVar()
        self.remember = tk.BooleanVar()
        self.link_status = tk.StringVar(value="사진에서 검토할 얼굴을 선택하세요.")
        section = ttk.LabelFrame(parent, text="얼굴 검토")
        section.pack(fill="x", pady=(0, 7))

        header = ttk.Frame(section)
        header.pack(fill="x")
        self.thumbnail = ttk.Label(header, text="얼굴", width=10, anchor="center", style="Muted.TLabel")
        self.thumbnail.pack(side="left", padx=(0, 6))
        ttk.Label(header, textvariable=self.link_status, wraplength=175).pack(side="left", fill="x", expand=True)
        ttk.Label(section, text="사진에 표시할 이름").pack(anchor="w")
        self.name_entry = ttk.Entry(section, textvariable=self.name)
        self.name_entry.pack(fill="x")
        ttk.Label(section, text="등록 인물 검색").pack(anchor="w")
        self.search_entry = ttk.Entry(section, textvariable=self.search)
        self.search_entry.pack(fill="x")
        self.options = tk.Listbox(section, height=3, bg=panel_color, fg=text_color,
                                  selectbackground=accent_color, selectforeground=background_color,
                                  highlightthickness=0, exportselection=False)
        self.options.pack(fill="x")
        self.options.bind("<<ListboxSelect>>", self.choose)
        self.options.bind("<Return>", self.confirm_selection)
        self.search_entry.bind("<Down>", self.focus_results)
        self.name_entry.bind("<Control-Return>", self.confirm_selection)
        self.search_entry.bind("<Control-Return>", self.confirm_selection)

        links = ttk.Frame(section)
        links.pack(fill="x")
        self.display = ttk.Button(links, text="표시만", command=self.display_only)
        self.display.pack(side="left", fill="x", expand=True)
        self.new = ttk.Button(links, text="새 인물", command=self.new_person)
        self.new.pack(side="left", fill="x", expand=True)
        self.note_entry = ttk.Entry(section, textvariable=self.note)
        self.note_entry.pack(fill="x", pady=(2, 0))
        self.note_label = ttk.Label(section, text="새 인물 구분 메모 (선택)", style="Muted.TLabel")
        self.note_label.pack(anchor="w")
        self.remember_toggle = ttk.Checkbutton(section, text="다음에도 이 얼굴 기억하기", variable=self.remember,
                                              command=self.remember_changed)
        self.remember_toggle.pack(anchor="w")
        ttk.Label(section, text="얼굴 예시는 이 PC에 저장되며 인물 관리에서 삭제할 수 있습니다.",
                  wraplength=268, style="Muted.TLabel").pack(anchor="w")
        buttons = ttk.Frame(section)
        buttons.pack(fill="x")
        self.confirm = ttk.Button(buttons, text="확인 후 다음", style="Accent.TButton", command=self.apply)
        self.confirm.pack(side="left", fill="x", expand=True)
        self.confirm.bind("<Return>", self.confirm_selection)
        self.exclude = ttk.Button(buttons, text="제외", command=editor.remove_label)
        self.exclude.pack(side="right", fill="x", expand=True, padx=(4, 0))
        self.search.trace_add("write", lambda *_: self.render_matches())

    def show(self, label, photo, people, use_db):
        self.label = label
        self.people = people if use_db else []
        self.use_db = use_db
        self.person_id = label.person_id if label else None
        self.mode = "existing" if self.person_id is not None else (
            "new" if label and label.new_person_name else "display"
        )
        self.name.set(label.name if label else "")
        self.note.set(label.note if label else "")
        self.search.set("")
        self.remember.set(bool(label and label.remember))
        self.thumbnail_image = None
        if label is not None and label.face_box and photo:
            x0, y0, x1, y1 = label.face_box
            pad = max(x1 - x0, y1 - y0) // 7
            crop = photo.crop((max(x0 - pad, 0), max(y0 - pad, 0),
                               min(x1 + pad, photo.width), min(y1 + pad, photo.height)))
            crop.thumbnail((88, 73))
            self.thumbnail_image = ImageTk.PhotoImage(crop)
        self.thumbnail.configure(image=self.thumbnail_image if self.thumbnail_image else "",
                                 text="수동 이름표" if label and not label.face_box else "얼굴")
        self.exclude.configure(text="다시 포함" if label and label.excluded else "제외",
                               state="normal" if label else "disabled")
        self.sync()

    def render_matches(self):
        terms = self.search.get().casefold().split()
        self.matches = [(identifier, name, note) for identifier, name, note in self.people
                        if all(term in f"{name} {note} #{identifier}".casefold() for term in terms)]
        self.options.configure(state="normal")
        self.options.delete(0, "end")
        for identifier, name, note in self.matches:
            detail = f"{note} · " if note else ""
            self.options.insert("end", f"{name} · {detail}#{identifier}")
        if self.label is None or self.label.excluded or not self.label.face_box or not self.use_db:
            self.options.configure(state="disabled")

    def focus_results(self, _event):
        if self.matches and str(self.options.cget("state")) == "normal":
            self.options.selection_set(0)
            self.options.activate(0)
            self.options.focus_set()
            self.choose()
        return "break"

    def choose(self, _event=None):
        if not self.options.curselection():
            return
        identifier, name, _ = self.matches[self.options.curselection()[0]]
        if (self.mode, self.person_id) != ("existing", identifier):
            self.remember.set(False)
        self.mode, self.person_id = "existing", identifier
        self.name.set(name)
        self.sync()

    def display_only(self):
        self.mode, self.person_id = "display", None
        self.remember.set(False)
        self.sync()

    def new_person(self):
        if self.mode != "new":
            self.remember.set(False)
        self.mode, self.person_id = "new", None
        self.sync()
        self.name_entry.focus_set()

    def sync(self):
        editable = self.label is not None and not self.label.excluded
        linkable = bool(editable and self.label.face_box and self.use_db)
        can_remember = bool(linkable and self.label.trainable and self.mode != "display")
        for widget in (self.name_entry, self.confirm, self.display):
            widget.configure(state="normal" if editable else "disabled")
        for widget in (self.search_entry, self.new):
            widget.configure(state="normal" if linkable else "disabled")
        self.note_entry.configure(state="normal" if linkable and self.mode == "new" else "disabled")
        self.remember_toggle.configure(state="normal" if can_remember else "disabled")
        if not can_remember:
            self.remember.set(False)
        if not editable:
            status = "이번 사진에서 제외됨" if self.label else "사진에서 검토할 얼굴을 선택하세요."
        elif self.mode == "existing":
            person = next((item for item in self.people if item[0] == self.person_id), None)
            identity = f"{person[1]} · {person[2] or f'#{person[0]}'}" if person else self.name.get()
            status = f"{self.label.status} · {identity}"
        elif self.mode == "new":
            status = "새 인물 · 기억하기를 선택하면 저장 시 등록"
        else:
            status = f"{self.label.status} · 이번 사진에만 표시"
        if linkable and not self.label.trainable:
            status += "\n얼굴 예시 품질 기준 미달"
        self.link_status.set(status)

    def remember_changed(self):
        label = self.label
        if label is None or not label.confirmed or label.excluded or self.editor.loading:
            return
        existing = self.mode == "existing" and label.person_id == self.person_id
        pending = self.mode == "new" and label.new_person_name == self.name.get().strip()
        if (existing or pending) and label.remember != self.remember.get():
            self.editor.record()
            label.remember = self.remember.get()
            self.editor.changed()

    def confirm_selection(self, _event):
        self.apply()
        return "break"

    def apply(self):
        if self.label and not self.label.excluded:
            self.editor.confirm_label(
                self.label, self.name.get(), self.person_id, self.mode,
                self.remember.get(), self.note.get()
            )
