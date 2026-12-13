import hashlib
import re
from pathlib import Path
from threading import BoundedSemaphore
from typing import Protocol
from uuid import uuid4

from fastapi import HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

from app.cv_text import DOCX, PDF, docx_root
from app.db import config
from app.document_extract import FORMATS
from app.document_local import run_local

upload_validation_slots = BoundedSemaphore(2)


class Storage(Protocol):
    def save(
        self, upload: UploadFile, *, master_cv: bool = False, supporting: bool = False
    ) -> dict: ...
    def download(self, key: str, name: str, media_type: str) -> Response: ...
    def remove(self, key: str) -> None: ...
    def probe(self) -> None: ...
    def open(self, key: str): ...


class LocalStorage:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def _path(self, key):
        if not re.fullmatch(r"[a-f0-9]{32}", key):
            raise ValueError("Invalid storage key")
        return self.root / key

    def save(self, upload, *, master_cv=False, supporting=False):
        name = (upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not name or len(name) > 255 or any(ord(char) < 32 or ord(char) == 127 for char in name):
            raise HTTPException(422, "Invalid filename")
        formats = (
            FORMATS if supporting else {".pdf": PDF, ".docx": DOCX} if master_cv else {".pdf": PDF}
        )
        media_type = formats.get(Path(name).suffix.lower())
        if media_type is None or (not supporting and upload.content_type != media_type):
            raise HTTPException(
                415,
                "Upload a PDF, DOCX, PNG or JPEG"
                if supporting
                else "Upload a PDF or DOCX"
                if master_cv
                else "Upload a PDF document",
            )
        if media_type == PDF and upload.file.read(5) != b"%PDF-":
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
            if supporting:
                if not upload_validation_slots.acquire(blocking=False):
                    raise HTTPException(429, "Document validation is busy. Try again shortly")
                try:
                    run_local(
                        path,
                        media_type,
                        pages_limit=config.document_max_pages,
                        pixel_limit=config.document_max_pixels,
                    )
                except (ValueError, OSError) as error:
                    raise HTTPException(
                        415,
                        str(error)
                        if isinstance(error, ValueError)
                        else "Local validation is unavailable",
                    ) from None
                finally:
                    upload_validation_slots.release()
            elif media_type == DOCX:
                try:
                    with path.open("rb") as source:
                        docx_root(source)
                except Exception:  # noqa: BLE001
                    raise HTTPException(
                        415, "File contents do not match a supported DOCX"
                    ) from None
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return {
            "storage_key": key,
            "original_filename": name,
            "mime_type": media_type,
            "size": size,
            "checksum": digest.hexdigest(),
            "category": "master_cv" if master_cv else "document",
        }

    def open(self, key):
        return self._path(key).open("rb")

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
