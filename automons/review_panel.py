from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk

from PIL import ImageTk


@dataclass
class Draft:
    name: str = ""
    person_id: int | None = None
    mode: str = "display"
    remember: bool = False
    note: str = ""
    alias: bool = False

    @classmethod
    def from_label(cls, label):
        if label is None:
            return cls()
        mode = ("existing" if label.person_id is not None
                else "new" if label.new_person_name else "display")
        return cls(label.name, label.person_id, mode, label.remember, label.note)

    def change_name(self, name):
        if self.name == name:
            return
        if self.mode == "existing" and not self.alias:
            self.person_id = None
            self.mode = "display"
            self.remember = False
            self.note = ""
        self.name = name


class ReviewPanel:
    def __init__(self, parent, actions, editor, panel_color, text_color, accent_color, background_color):
        self.editor = editor
        self.label = None
        self.people = []
        self.matches = []
        self.use_db = True
        self.drafts = {}
        self.draft = Draft()
        self.updating = False
        self.search_open = False
        self.name = tk.StringVar()
        self.note = tk.StringVar()
        self.remember = tk.BooleanVar()
        self.link_status = tk.StringVar()
        self.identity_status = tk.StringVar()
        self.header = ttk.Frame(parent)
        self.header.pack(fill="x", pady=(0, 9))
        self.thumbnail = ttk.Label(self.header, width=10, anchor="center", style="Muted.TLabel")
        self.thumbnail.pack(side="left", padx=(0, 8))
        ttk.Label(self.header, textvariable=self.link_status, wraplength=185,
                  style="Title.TLabel").pack(side="left", fill="x", expand=True)
        self.entry_row = ttk.Frame(parent)
        self.entry_row.pack(fill="x")
        ttk.Label(self.entry_row, text="사진에 쓸 이름").pack(anchor="w")
        line = ttk.Frame(self.entry_row)
        line.pack(fill="x")
        self.name_entry = ttk.Entry(line, textvariable=self.name)
        self.name_entry.pack(side="left", fill="x", expand=True)
        self.link_menu = ttk.Menubutton(line, text="변경")
        self.link_menu.pack(side="right", padx=(4, 0))
        self.menu = tk.Menu(self.link_menu, tearoff=False)
        self.link_menu.configure(menu=self.menu)
        self.options = tk.Listbox(parent, height=3, bg=panel_color, fg=text_color,
                                  selectbackground=accent_color, selectforeground=background_color,
                                  highlightthickness=0, exportselection=False)
        self.options.bind("<ButtonRelease-1>", self.choose)
        self.options.bind("<Return>", self.choose)
        self.options.bind("<Escape>", self.hide_search)
        self.name_entry.bind("<Down>", self.focus_results)
        self.name_entry.bind("<Escape>", self.hide_search)
        # Plain Enter in an entry may be completing Korean composition.
        self.name_entry.bind("<Control-Return>", self.confirm_selection)

        self.confirm_row = ttk.Frame(self.entry_row)
        self.confirm = ttk.Button(self.confirm_row, text="확인 후 다음", style="Accent.TButton", command=self.apply)
        self.confirm.pack(side="left")
        self.confirm.bind("<Return>", self.confirm_selection)
        self.name_pending = ttk.Label(self.confirm_row, text="아직 적용되지 않은 이름",
                                      style="Muted.TLabel", wraplength=135)

        self.memory = ttk.Frame(parent)
        self.remember_toggle = ttk.Checkbutton(self.memory, text="다음에도 이 얼굴 기억하기",
                                              variable=self.remember, command=self.remember_changed)
        self.remember_toggle.pack(anchor="w")
        self.registration = ttk.Label(self.memory, textvariable=self.identity_status,
                                      wraplength=282, style="Muted.TLabel")
        self.registration.pack(fill="x", pady=(3, 0))
        self.note_row = ttk.Frame(self.memory)
        ttk.Label(self.note_row, text="구분 메모 (선택)", style="Muted.TLabel").pack(anchor="w")
        self.note_entry = ttk.Entry(self.note_row, textvariable=self.note)
        self.note_entry.pack(fill="x")
        self.note_entry.bind("<Control-Return>", self.confirm_selection)
        self.exclude = ttk.Button(actions, text="이번 사진에서 제외", command=editor.remove_label)
        self.exclude.pack(side="left")
        self.name.trace_add("write", self.name_changed)
        self.note.trace_add("write", self.note_changed)

    def update_confirmation(self, *, visible, has_next):
        self.confirm.configure(text="확인 후 다음" if has_next else "이름 적용")
        if visible:
            self.confirm_row.pack(fill="x", pady=(5, 0))
        else:
            self.confirm_row.pack_forget()
        text = self.name.get().strip()
        if visible and text and self.label and text != self.label.name:
            self.name_pending.pack(side="left", padx=(8, 0))
        else:
            self.name_pending.pack_forget()

    def reset(self):
        self.drafts.clear()

    def forget(self, label):
        self.drafts.pop(label.review_id, None)

    def has_drafts(self, labels):
        return any(self.drafts.get(label.review_id) not in (None, Draft.from_label(label)) for label in labels)

    def disable_remember(self, labels, *, clear_link=False):
        for label in labels:
            draft = self.drafts.get(label.review_id)
            if draft:
                draft.remember = False
                if clear_link:
                    draft.mode, draft.person_id, draft.alias = "display", None, False

    def show(self, label, photo, people, use_db):
        if self.label is None or label is None or self.label.review_id != label.review_id:
            self.search_open = False
        self.label, self.people, self.use_db = label, people, use_db
        self.draft = self.drafts.get(label.review_id, Draft.from_label(label)) if label else Draft()
        if self.draft.person_id is not None and not any(p[0] == self.draft.person_id for p in people):
            self.draft.person_id = None
            self.draft.mode, self.draft.alias, self.draft.remember = "display", False, False
        self.thumbnail_image = None
        if label is not None and label.face_box and photo:
            x0, y0, x1, y1 = label.face_box
            pad = max(x1 - x0, y1 - y0) // 7
            crop = photo.crop((max(x0 - pad, 0), max(y0 - pad, 0),
                               min(x1 + pad, photo.width), min(y1 + pad, photo.height)))
            crop.thumbnail((92, 72))
            self.thumbnail_image = ImageTk.PhotoImage(crop)
        title = "수동 이름표" if label and not label.face_box else ""
        self.thumbnail.configure(image=self.thumbnail_image or "", text=title)
        self.write_fields()
        self.sync()

    def write_fields(self):
        self.updating = True
        try:
            self.name.set(self.draft.name)
            self.note.set(self.draft.note)
            self.remember.set(self.draft.remember)
        finally:
            self.updating = False

    def cache(self):
        if self.label:
            if self.draft == Draft.from_label(self.label):
                self.forget(self.label)
            else:
                self.drafts[self.label.review_id] = self.draft
        self.editor.update_review_actions()

    def name_changed(self, *_):
        if self.updating or self.label is None:
            return
        self.draft.change_name(self.name.get())
        self.remember.set(self.draft.remember)
        self.search_open = not self.draft.alias
        self.cache()
        self.sync()

    def note_changed(self, *_):
        if not self.updating and self.label:
            self.draft.note = self.note.get()
            self.cache()

    def focus_results(self, _event):
        self.search_open = True
        self.render_matches()
        if self.matches:
            self.options.selection_set(0)
            self.options.activate(0)
            self.options.focus_set()
        return "break"

    def hide_search(self, _event=None):
        if not self.search_open:
            return None
        self.search_open = False
        self.options.pack_forget()
        self.name_entry.focus_set()
        return "break"

    def render_matches(self):
        terms = self.name.get().casefold().split()
        self.matches = [item for item in self.people
                        if all(term in f"{item[1]} {item[2]} #{item[0]}".casefold() for term in terms)
                        ] if self.search_open and self.linkable() and terms else []
        self.options.delete(0, "end")
        if self.matches:
            for identifier, name, note in self.matches:
                detail = f"{note} · " if note else ""
                self.options.insert("end", f"{name} · {detail}#{identifier}")
            self.options.pack(fill="x", after=self.entry_row, pady=(3, 0))
        else:
            self.options.pack_forget()

    def choose(self, _event=None):
        if self.options.curselection():
            identifier, name, _ = self.matches[self.options.curselection()[0]]
            self.draft = Draft(name, identifier, "existing")
            self.write_fields()
            self.cache()
            self.hide_search()
            self.sync()
        return "break"

    def set_mode(self, mode):
        if mode == "alias":
            self.draft.alias = self.draft.person_id is not None
            self.name_entry.focus_set()
        else:
            self.draft.mode, self.draft.person_id, self.draft.alias = mode, None, False
            self.draft.remember = False
        self.search_open = False
        self.write_fields()
        self.cache()
        self.sync()

    def new_person(self):
        self.set_mode("new")

    def linkable(self):
        return bool(self.label and not self.label.excluded and self.label.face_box and self.use_db)

    def sync(self):
        editable = bool(self.label and not self.label.excluded)
        linkable = self.linkable()
        can_remember = bool(linkable and self.label.trainable)
        self.name_entry.configure(state="normal" if editable else "disabled")
        self.confirm.configure(state="normal" if editable and self.name.get().strip() else "disabled")
        self.exclude.configure(text="다시 포함" if self.label and self.label.excluded else "이번 사진에서 제외",
                               state="normal" if self.label else "disabled")
        self.menu.delete(0, "end")
        self.menu.add_command(label="이번 사진에만 표시", command=lambda: self.set_mode("display"))
        self.menu.add_command(label="새 인물로 기억", command=self.new_person,
                              state="normal" if can_remember else "disabled")
        self.menu.add_command(label="연결 유지하고 표시 이름만 변경", command=lambda: self.set_mode("alias"),
                              state="normal" if self.draft.person_id is not None else "disabled")
        if linkable:
            self.link_menu.pack(side="right", padx=(4, 0))
        else:
            self.link_menu.pack_forget()
        if can_remember:
            self.memory.pack(fill="x", pady=(9, 0))
        else:
            self.memory.pack_forget()
        status = self.label.status if self.label else "캔버스에서 이름표를 추가하세요."
        person = next((item for item in self.people if item[0] == self.draft.person_id), None)
        identity = f"{person[1]} · {person[2] or f'#{person[0]}'}" if person else ""
        if editable and identity:
            status = f"{status}\n{identity}"
        if editable and self.label and not can_remember:
            status += "\n이번 사진에만 표시"
        if self.draft.alias:
            status += "\n등록 인물 연결 유지"
        self.link_status.set(status)
        if can_remember and self.remember.get():
            self.identity_status.set(
                f"등록 대상 · {identity or (self.name.get().strip() or '새 인물')}\n복사본 저장에 성공하면 이 PC에 기억해요."
            )
        else:
            self.identity_status.set("")
        if can_remember and self.remember.get() and self.draft.mode == "new":
            self.note_row.pack(fill="x", pady=(5, 0))
        else:
            self.note_row.pack_forget()
        self.render_matches()

    def remember_changed(self):
        self.draft.remember = self.remember.get()
        if self.draft.remember and self.draft.mode == "display":
            self.draft.mode = "new"
        self.cache()
        self.sync()

    def confirm_selection(self, _event):
        self.apply()
        return "break"

    def apply(self):
        if self.label and not self.label.excluded:
            self.editor.confirm_label(self.label, self.name.get(), self.draft.person_id, self.draft.mode,
                                      self.remember.get(), self.note.get())
