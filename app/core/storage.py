"""Where uploaded files live. One small interface, so S3-compatible storage can replace
local disk later without touching callers.

Keys are content-addressed per firm (`<firm>/<sha256[:2]>/<sha256><ext>`): the same file
uploaded twice is stored once, and a key never leaks another firm's file.
"""

import hashlib
import os
import re
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings

_EXT = re.compile(r"^\.[a-z0-9]{1,8}$")


class FileStore(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def storage_key(firm_id: uuid.UUID, sha256: str, filename: str) -> str:
    ext = Path(filename).suffix.lower()
    return f"{firm_id}/{sha256[:2]}/{sha256}{ext if _EXT.match(ext) else ''}"


class LocalFileStore:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"storage key escapes the storage folder: {key!r}")
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        if path.exists():
            return  # content-addressed: already stored
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
        tmp.write_bytes(data)
        tmp.replace(path)  # atomic: a reader never sees half a file

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()


@lru_cache
def get_file_store() -> FileStore:
    return LocalFileStore(Path(get_settings().storage_dir))
