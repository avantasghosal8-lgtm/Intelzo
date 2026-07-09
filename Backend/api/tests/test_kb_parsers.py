from __future__ import annotations

import io

from app.kb_parsers import chunk_text, parse_csv, parse_docx, parse_xlsx


def test_chunk_text_splits_long_text_with_overlap():
    text = " ".join(f"word{i}" for i in range(500))
    chunks = chunk_text(text, window=100, overlap=20)
    assert len(chunks) > 1
    # Consecutive chunks share the overlap region.
    first_words = chunks[0].split()
    second_words = chunks[1].split()
    assert first_words[-20:] == second_words[:20]


def test_chunk_text_short_text_single_chunk():
    assert chunk_text("just a few words") == ["just a few words"]


def test_chunk_text_empty_string():
    assert chunk_text("") == []
    assert chunk_text("   ") == []


def test_parse_csv_includes_header_context_per_row():
    csv_bytes = b"item,price\nMargherita,250\nPepperoni,300\n"
    text = parse_csv(csv_bytes)
    assert "item: Margherita, price: 250" in text
    assert "item: Pepperoni, price: 300" in text


def test_parse_docx_extracts_paragraph_text():
    from docx import Document

    buf = io.BytesIO()
    doc = Document()
    doc.add_paragraph("Our clinic is open weekdays.")
    doc.add_paragraph("Weekend hours are by appointment.")
    doc.save(buf)

    text = parse_docx(buf.getvalue())
    assert "Our clinic is open weekdays." in text
    assert "Weekend hours are by appointment." in text


def test_parse_xlsx_includes_header_context_per_row():
    from openpyxl import Workbook

    buf = io.BytesIO()
    wb = Workbook()
    ws = wb.active
    ws.append(["item", "price"])
    ws.append(["Margherita", 250])
    wb.save(buf)

    text = parse_xlsx(buf.getvalue())
    assert "item: Margherita" in text
    assert "price: 250" in text
