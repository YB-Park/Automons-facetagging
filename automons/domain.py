from copy import copy
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import uuid4


@dataclass
class Label:
    anchor: tuple[int, int]
    face_box: tuple[int, int, int, int] | None = None
    name: str = ""
    person_id: int | None = None
    position: tuple[int, int] | None = None
    color: str | None = None
    size: int | None = None
    embedding: bytes | None = field(default=None, repr=False)
    trainable: bool = False
    confirmed: bool = False
    remember: bool = False
    new_person_name: str | None = None
    note: str = ""
    excluded: bool = False
    pinned: bool = False
    review_id: str = field(default_factory=lambda: uuid4().hex, repr=False)

    @property
    def display_name(self) -> str:
        return self.name or "미등록"

    @property
    def printable(self) -> bool:
        return bool(self.confirmed and self.name and not self.excluded)

    @property
    def registration_requested(self) -> bool:
        return bool(
            self.printable and self.remember and self.trainable and self.face_box and self.embedding
            and (self.person_id is not None or self.new_person_name)
        )

    @property
    def status(self) -> str:
        if self.excluded:
            return "제외"
        if self.printable:
            return "확인"
        return "자동 제안" if self.name else "이름 없음"


@dataclass(frozen=True)
class Stamp:
    moment: datetime
    alignment: str = "오른쪽"

    @property
    def text(self) -> str:
        return self.moment.strftime("%Y.%m.%d %H:%M")


@dataclass
class Snapshot:
    labels: list[Label]
    active_index: int | None
    style: tuple[Any, ...]

    @classmethod
    def capture(cls, labels, active, style):
        active_index = next((i for i, item in enumerate(labels) if item is active), None)
        return cls([copy(label) for label in labels], active_index, style)

    def restore(self):
        labels = [copy(label) for label in self.labels]
        return labels, labels[self.active_index] if self.active_index is not None else None, self.style

    def same_edit(self, other):
        return self.labels == other.labels and self.style == other.style


class History:
    def __init__(self):
        self.past: list[Snapshot] = []
        self.future: list[Snapshot] = []

    def record(self, state):
        self.past.append(state)
        if len(self.past) > 80:
            self.past.pop(0)
        self.future.clear()

    def undo(self, current):
        if self.past:
            self.future.append(current)
            return self.past.pop()
        return None

    def redo(self, current):
        if self.future:
            self.past.append(current)
            return self.future.pop()
        return None

    def clear_remember(self, face_boxes):
        for state in (*self.past, *self.future):
            for label in state.labels:
                if label.face_box in face_boxes:
                    label.remember = False
