"""Safe storage of uploaded files. Originals are never modified."""
from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.core.config import get_settings
from app.signal_processing.io import ParseError, detect_format

SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name: str) -> str:
    base = Path(name or "upload").name
    return SAFE_NAME.sub("_", base)[:150] or "upload"


async def save_upload(file: UploadFile, subdir: str = "") -> dict:
    settings = get_settings()
    limit = settings.max_upload_mb * 1024 * 1024
    name = safe_filename(file.filename or "upload.csv")
    head = await file.read(8192)
    try:
        fmt = detect_format(name, head)
    except ParseError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    target_dir = settings.upload_dir / subdir if subdir else settings.upload_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{uuid.uuid4().hex}_{name}"
    h = hashlib.sha256()
    size = 0
    with path.open("wb") as fh:
        chunk = head
        while chunk:
            size += len(chunk)
            if size > limit:
                fh.close()
                path.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail=f"File exceeds the {settings.max_upload_mb} MB upload limit.")
            h.update(chunk)
            fh.write(chunk)
            chunk = await file.read(1024 * 1024)
    if size == 0:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    return {"path": str(path), "size": size, "sha256": h.hexdigest(), "format": fmt, "filename": name}
