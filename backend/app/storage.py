import hashlib
import re
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from fastapi import HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

from app.db import config


class Storage(Protocol):
    def save(self, upload: UploadFile) -> dict: ...
    def download(self, key: str, name: str, media_type: str) -> Response: ...
    def remove(self, key: str) -> None: ...
    def probe(self) -> None: ...


class LocalStorage:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def _path(self, key):
        if not re.fullmatch(r"[a-f0-9]{32}", key):
            raise ValueError("Invalid storage key")
        return self.root / key

    def save(self, upload):
        name = (upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not name or len(name) > 255 or any(ord(char) < 32 or ord(char) == 127 for char in name):
            raise HTTPException(422, "Invalid filename")
        # Phase 01 accepts PDF only. Serve as an attachment and never render it inline.
        if (Path(name).suffix.lower(), upload.content_type) != (".pdf", "application/pdf"):
            raise HTTPException(415, "Upload a PDF document")
        if upload.file.read(5) != b"%PDF-":
            raise HTTPException(415, "File contents do not match a PDF document")
        upload.file.seek(0)
        key = uuid4().hex
        path = self._path(key)
        digest = hashlib.sha256()
        size = 0
        try:
            with path.open("xb") as target:
                while chunk := upload.file.read(64 * 1024):
                    size += len(chunk)
                    if size > config.max_upload_size_mb * 1024**2:
                        raise HTTPException(413, "File exceeds the upload limit")
                    target.write(chunk)
                    digest.update(chunk)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return {
            "storage_key": key,
            "original_filename": name,
            "mime_type": "application/pdf",
            "size": size,
            "checksum": digest.hexdigest(),
            "category": "document",
        }

    def download(self, key, name, media_type):
        path = self._path(key)
        if not path.is_file():
            raise HTTPException(503, "File storage is unavailable")
        return FileResponse(path, filename=name, media_type=media_type)

    def remove(self, key):
        self._path(key).unlink(missing_ok=True)

    def probe(self):
        from tempfile import NamedTemporaryFile

        with NamedTemporaryFile(dir=self.root) as probe:
            probe.write(b"ok")
            probe.flush()
            probe.seek(0)
            if probe.read() != b"ok":
                raise OSError("Storage probe failed")


storage: Storage = LocalStorage(config.storage_root)
