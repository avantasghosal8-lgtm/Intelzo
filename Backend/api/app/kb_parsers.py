"""Document parsing + chunking for the Knowledge Base (Phase 3.3,
document/Phases/phase-3.3-knowledge-base.md §3). Deliberately thin,
permissively-licensed libraries (`pypdf`, `python-docx`, `openpyxl`) rather
than a kitchen-sink parsing framework — one small function per format.
"""

from __future__ import annotations

import csv
import io

from docx import Document as DocxDocument
from openpyxl import load_workbook
from pypdf import PdfReader


def parse_text(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def parse_csv(data: bytes) -> str:
    text = data.decode("utf-8", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return ""
    header = rows[0]
    lines = []
    for row in rows[1:]:
        # Row-wise with header context, so a chunk like "Price: 250, Item:
        # Margherita Pizza" is self-describing on its own — the same reason
        # a spreadsheet row needs its header, not just raw cell values.
        pairs = ", ".join(f"{h}: {v}" for h, v in zip(header, row) if h)
        if pairs:
            lines.append(pairs)
    return "\n".join(lines)


def parse_pdf(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return "\n\n".join(page.extract_text() or "" for page in reader.pages)


def parse_docx(data: bytes) -> str:
    doc = DocxDocument(io.BytesIO(data))
    return "\n".join(p.text for p in doc.paragraphs if p.text.strip())


def parse_xlsx(data: bytes) -> str:
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    lines: list[str] = []
    for ws in wb.worksheets:
        rows_iter = ws.iter_rows(values_only=True)
        header = next(rows_iter, None)
        if header is None:
            continue
        header = [str(h) if h is not None else "" for h in header]
        for row in rows_iter:
            pairs = ", ".join(f"{h}: {v}" for h, v in zip(header, row) if h and v is not None)
            if pairs:
                lines.append(pairs)
    return "\n".join(lines)


EXTENSION_PARSERS = {
    ".txt": parse_text,
    ".md": parse_text,
    ".csv": parse_csv,
    ".pdf": parse_pdf,
    ".docx": parse_docx,
    ".xlsx": parse_xlsx,
}


def chunk_text(text: str, *, window: int = 220, overlap: int = 40) -> list[str]:
    """Fixed-size word-window chunks with overlap — simple, deterministic,
    format-agnostic. `window`/`overlap` are word counts, not tokens (no
    tokenizer dependency needed for this pass)."""
    words = text.split()
    if not words:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(words):
        end = min(start + window, len(words))
        chunk = " ".join(words[start:end]).strip()
        if chunk:
            chunks.append(chunk)
        if end == len(words):
            break
        start = end - overlap
    return chunks
