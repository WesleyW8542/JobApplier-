from fastapi import HTTPException, Request, UploadFile, status

from app.core.config import Settings


def read_upload(request: Request, file: UploadFile, settings: Settings) -> bytes:
    """Read an uploaded file, never more than ``max_upload_bytes`` (413 beyond it)."""
    # Reject oversized bodies early when the client declares the size.
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > settings.max_upload_bytes + 64 * 1024:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File is too large.")
    data = file.file.read(settings.max_upload_bytes + 1)  # never read more than the cap
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File is too large.")
    return data
