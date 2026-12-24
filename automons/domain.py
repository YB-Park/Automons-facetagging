from dataclasses import dataclass, field
from datetime import datetime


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

    @property
    def display_name(self) -> str:
        return self.name or "미등록"


@dataclass(frozen=True)
class Stamp:
    moment: datetime
    alignment: str = "오른쪽"

    @property
    def text(self) -> str:
        return self.moment.strftime("%Y.%m.%d %H:%M")
