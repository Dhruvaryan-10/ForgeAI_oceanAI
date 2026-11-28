"""Turn a folder of documents into DocInfo records and retrievable Chunks.

The system runs live on documents nobody has seen, so a single bad file must never stop a
run: every per-file problem becomes a human-readable warning. Only a missing folder raises.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from pathlib import Path

from pypdf import PdfReader

from .schemas import Chunk, DocInfo

log = logging.getLogger(__name__)

SUPPORTED_KINDS = {".pdf": "pdf", ".txt": "txt", ".md": "md", ".csv": "csv"}
PREVIEW_CHARS = 400
# Fewer extracted characters per page than this suggests a scanned (image-only) PDF.
SCANNED_CHARS_PER_PAGE = 30


class SkipFile(Exception):
    """Raised inside a reader to skip one file with a readable reason."""


# ------------------------------------------------------------------ chunking


def chunk_text(text: str, size: int = 800, overlap: int = 150, heading_split: bool = True) -> list[str]:
    """Split text into chunks of about `size` characters, respecting sections and paragraphs.

    A markdown heading line ("# ...", "## ...") always starts a new chunk, so each section
    is its own retrievable unit; otherwise a short topic's words get diluted by unrelated
    neighbouring sections. Within a section, paragraphs are packed until the next one would
    overflow, a paragraph longer than `size` is cut on word boundaries, and each new chunk
    starts with the last ~`overlap` characters of the previous one, so an answer that
    straddles a boundary is still retrievable.
    """
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError("need size > 0 and 0 <= overlap < size")
    sections = re.split(r"(?m)^(?=#{1,6} )", text) if heading_split else [text]
    return [chunk for section in sections for chunk in _chunk_section(section, size, overlap)]


def _chunk_section(text: str, size: int, overlap: int) -> list[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    pieces: list[str] = []
    for paragraph in paragraphs:
        pieces.extend(_split_long(paragraph, size) if len(paragraph) > size else [paragraph])

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        if current and len(current) + 2 + len(piece) > size:
            chunks.append(current)
            current = _tail(current, overlap)
        current = f"{current}\n\n{piece}" if current else piece
    if current:
        chunks.append(current)
    return chunks


def _split_long(paragraph: str, size: int) -> list[str]:
    """Cut one oversized paragraph into word-boundary pieces of at most `size` chars."""
    words, pieces, current = paragraph.split(), [], ""
    for word in words:
        if current and len(current) + 1 + len(word) > size:
            pieces.append(current)
            current = ""
        current = f"{current} {word}" if current else word  # one giant "word" may exceed size
    if current:
        pieces.append(current)
    return pieces


def _tail(text: str, overlap: int) -> str:
    """The last `overlap` characters of text, starting on a word boundary."""
    if overlap == 0:
        return ""
    tail = text[-overlap:]
    space = tail.find(" ")
    return tail[space + 1:] if 0 <= space < len(tail) - 1 else tail


# ------------------------------------------------------------------ readers


def decode_text(raw: bytes) -> str:
    """Decode bytes as text, rejecting files that are clearly binary."""
    if b"\x00" in raw[:4096]:
        raise SkipFile("looks like a binary file, not text")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Legacy Windows/Latin-1 text: decode anyway rather than lose the document.
        return raw.decode("cp1252", errors="replace")


def _read_text(path: Path, rel: str, kind: str, size: int, overlap: int,
               heading_split: bool) -> tuple[DocInfo, list[Chunk]]:
    text = decode_text(path.read_bytes()).strip()
    if not text:
        raise SkipFile("file is empty")
    chunks = [Chunk(doc=rel, idx=i, text=t) for i, t in enumerate(chunk_text(text, size, overlap, heading_split))]
    return _info(rel, kind, text, chunks), chunks


def _read_pdf(path: Path, rel: str, size: int, overlap: int,
              warnings: list[str]) -> tuple[DocInfo, list[Chunk]]:
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            reader.decrypt("")  # many "encrypted" PDFs only lack an owner password
        pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:  # pypdf raises many types on corrupt files
        raise SkipFile(f"could not parse PDF ({type(exc).__name__})") from exc
    if not pages:
        raise SkipFile("PDF has no pages")

    chunks: list[Chunk] = []
    for page_no, page_text in enumerate(pages, start=1):
        for piece in chunk_text(page_text, size, overlap) if page_text.strip() else []:
            chunks.append(Chunk(doc=rel, idx=len(chunks), text=piece, page=page_no))
    full_text = "\n\n".join(p.strip() for p in pages if p.strip())
    if len(full_text) < SCANNED_CHARS_PER_PAGE * len(pages):
        if not full_text:
            raise SkipFile("PDF has no extractable text (probably scanned images; OCR is not supported)")
        warnings.append(f"{rel}: very little text per page; it may be partly scanned, so content could be missing.")
    return _info(rel, "pdf", full_text, chunks), chunks


def _read_csv(path: Path, rel: str, rows_per_chunk: int) -> tuple[DocInfo, list[Chunk]]:
    """Group CSV rows ~N at a time. Rows are never split; each is written as 'col: value'."""
    text = decode_text(path.read_bytes())
    try:
        rows = [row for row in csv.reader(io.StringIO(text)) if any(cell.strip() for cell in row)]
    except csv.Error as exc:
        raise SkipFile(f"malformed CSV ({exc})") from exc
    if not rows:
        raise SkipFile("CSV is empty")
    header = [h.strip() or f"column_{i + 1}" for i, h in enumerate(rows[0])]
    body = rows[1:]
    if not body:
        raise SkipFile("CSV has a header but no data rows")

    chunks: list[Chunk] = []
    for start in range(0, len(body), rows_per_chunk):
        lines = [_format_row(header, row) for row in body[start:start + rows_per_chunk]]
        chunk_body = f"Columns: {', '.join(header)}\n" + "\n".join(lines)
        chunks.append(Chunk(doc=rel, idx=len(chunks), text=chunk_body))
    info = _info(rel, "csv", text, chunks)
    info.columns = header
    return info, chunks


def _format_row(header: list[str], row: list[str]) -> str:
    cells = [f"{name}: {value.strip()}" for name, value in zip(header, row)]
    extras = [value.strip() for value in row[len(header):] if value.strip()]
    return " | ".join(cells + extras)  # extra unnamed cells are kept, not dropped


def _info(rel: str, kind: str, text: str, chunks: list[Chunk]) -> DocInfo:
    preview = " ".join(text.split())[:PREVIEW_CHARS]
    return DocInfo(name=rel, kind=kind, n_chars=len(text), n_chunks=len(chunks), preview=preview)


# ------------------------------------------------------------------ public API


def load_folder(path: str | Path, chunk_size: int = 800, overlap: int = 150,
                csv_rows_per_chunk: int = 10, heading_split: bool = True) -> tuple[list[DocInfo], list[Chunk], list[str]]:
    """Load every supported file under `path` (recursively).

    Returns (docs, chunks, warnings). Raises only if the folder itself is missing.
    """
    folder = Path(path)
    if not folder.exists():
        raise FileNotFoundError(f"Documents folder not found: {folder}")
    if not folder.is_dir():
        raise NotADirectoryError(f"Expected a folder of documents, got a file: {folder}")

    docs: list[DocInfo] = []
    chunks: list[Chunk] = []
    warnings: list[str] = []
    files = sorted(p for p in folder.rglob("*") if p.is_file() and not p.name.startswith("."))

    for file in files:
        rel = file.relative_to(folder).as_posix()
        kind = SUPPORTED_KINDS.get(file.suffix.lower())
        if kind is None:
            warnings.append(f"{rel}: skipped, unsupported file type '{file.suffix or '(none)'}' "
                            f"(supported: {', '.join(SUPPORTED_KINDS)}).")
            continue
        try:
            if kind == "pdf":
                info, file_chunks = _read_pdf(file, rel, chunk_size, overlap, warnings)
            elif kind == "csv":
                info, file_chunks = _read_csv(file, rel, csv_rows_per_chunk)
            else:
                info, file_chunks = _read_text(file, rel, kind, chunk_size, overlap, heading_split)
        except SkipFile as exc:
            warnings.append(f"{rel}: skipped, {exc}.")
            continue
        except Exception as exc:  # last line of defence: never let one file crash a run
            log.exception("unexpected error reading %s", rel)
            warnings.append(f"{rel}: skipped, unexpected error ({type(exc).__name__}).")
            continue
        docs.append(info)
        chunks.extend(file_chunks)

    if not files:
        warnings.append(f"Folder {folder} contains no files.")
    elif not docs:
        warnings.append(f"No readable documents in {folder}.")
    return docs, chunks, warnings
