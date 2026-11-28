"""Upload validation and a small in-memory rate limiter."""

from __future__ import annotations

import re
import shutil
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import BinaryIO, Iterable

from .settings import ALLOWED_EXTENSIONS, ServerConfig


class UploadError(ValueError):
    """Rejected upload; the message is safe to show the user."""


def safe_filename(name: str, taken: set[str]) -> str:
    """Basename only, letters/digits/._- only, no leading dot, unique within the upload."""
    base = Path(name.replace("\\", "/")).name
    stem, suffix = Path(base).stem, Path(base).suffix.lower()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")[:80] or "document"
    candidate, n = f"{stem}{suffix}", 2
    while candidate.lower() in taken:
        candidate, n = f"{stem}_{n}{suffix}", n + 1
    taken.add(candidate.lower())
    return candidate


def save_uploads(files: Iterable[tuple[str, BinaryIO]], target: Path, config: ServerConfig) -> list[str]:
    """Validate every file into a temp dir first, then move the set into `target`.

    Nothing reaches the run folder unless the whole upload passes: count, extension, total size.
    """
    files = list(files)
    if not files:
        raise UploadError("Add at least one document (pdf, md, txt or csv).")
    if len(files) > config.max_files:
        raise UploadError(f"Too many files: {len(files)} (limit {config.max_files}).")
    staging = Path(tempfile.mkdtemp(prefix="forgeai-upload-"))
    try:
        taken: set[str] = set()
        total = 0
        names = []
        for original, stream in files:
            ext = Path(original or "").suffix.lower()
            if ext not in ALLOWED_EXTENSIONS:
                raise UploadError(f"'{Path(original or '?').name}' is not allowed; use pdf, md, txt or csv.")
            name = safe_filename(original, taken)
            with open(staging / name, "wb") as out:
                while chunk := stream.read(64 * 1024):
                    total += len(chunk)
                    if total > config.max_upload_bytes:
                        raise UploadError(f"Upload is larger than {config.max_upload_bytes // (1024 * 1024)} MB.")
                    out.write(chunk)
            names.append(name)
        target.mkdir(parents=True, exist_ok=True)
        for name in names:
            shutil.move(str(staging / name), target / name)
        return names
    finally:
        shutil.rmtree(staging, ignore_errors=True)


class RateLimiter:
    """At most `limit` events per `window` seconds per key (client address)."""

    def __init__(self, limit: int, window: float) -> None:
        self.limit, self.window = limit, window
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True
