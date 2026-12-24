import os
from pathlib import Path
import stat


def local_roots():
    if os.name != "nt":
        return [Path("/")]
    from ctypes import windll

    drives = windll.kernel32.GetLogicalDrives()
    return [Path(f"{chr(65 + bit)}:/") for bit in range(26)
            if drives & (1 << bit) and windll.kernel32.GetDriveTypeW(f"{chr(65 + bit)}:\\") in (2, 3, 5, 6)]


def local_path(path, *, new_file=False, new_parents=False):
    path = Path(os.path.abspath(path))
    if os.name == "nt":
        if Path(path.anchor) not in local_roots():
            raise ValueError("로컬 드라이브의 경로를 선택해 주세요.")
        if path.is_reserved():
            raise ValueError("윈도우에서 사용할 수 있는 파일 이름을 입력해 주세요.")
    for component in (*reversed(path.parents), path):
        try:
            details = component.lstat()
        except FileNotFoundError:
            if (component == path and new_file) or new_parents:
                break
            raise
        attributes = getattr(details, "st_file_attributes", 0)
        if attributes & (stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_OFFLINE |
                         0x00040000 | 0x00400000) or component.is_symlink():
            raise ValueError("로컬에 복사된 파일이나 일반 폴더를 선택해 주세요.")
    return path
