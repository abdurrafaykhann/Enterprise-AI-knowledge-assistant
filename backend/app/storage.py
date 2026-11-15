"""Private file storage. Keys are random and never derived from user filenames.

Files are only ever returned through the API after an authorization check; nothing here
produces a public URL.
"""

import secrets
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings


class Storage(Protocol):
    def put(self, org_id: str, data: bytes) -> str: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:  # blocks ../ traversal from a corrupted key
            raise ValueError("invalid storage key")
        return path

    def put(self, org_id: str, data: bytes) -> str:
        key = f"{org_id}/{secrets.token_hex(16)}"
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


def build_storage() -> Storage:
    s = get_settings()
    if s.storage_backend == "local":
        return LocalStorage(s.storage_path)
    raise NotImplementedError(f"storage backend '{s.storage_backend}' is not implemented")
