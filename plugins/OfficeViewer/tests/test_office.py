"""Tests for the Office Viewer plugin (renderer + PDF conversion).

Fixtures are created in-memory with python-docx / openpyxl / python-pptx,
then rendered by betteroffice and converted to PDF via ReportLab.
No system Office or LibreOffice is required.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

# Ensure project root is on the path so `office` package resolves.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from office.renderer import (  # noqa: E402
    OfficeRenderer,
    OfficeRenderError,
    RenderResult,
)
from office.pdf_convert import convert_to_pdf, _detect_format  # noqa: E402


# ---------------------------------------------------------------------------
# Fixtures: create minimal Office files on disk
# ---------------------------------------------------------------------------

@pytest.fixture()
def docx_file(tmp_path: Path) -> Path:
    from docx import Document

    p = tmp_path / "sample.docx"
    doc = Document()
    doc.add_heading("測試文件", level=1)
    doc.add_paragraph("這是第一段。")
    doc.add_paragraph("This is the second paragraph with English text.")
    for i in range(20):
        doc.add_paragraph(f"段落 {i}: 填充內容 filler content line {i}")
    doc.save(str(p))
    return p


@pytest.fixture()
def xlsx_file(tmp_path: Path) -> Path:
    from openpyxl import Workbook

    p = tmp_path / "sample.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws["A1"] = "姓名"
    ws["B1"] = "分數"
    for i in range(2, 8):
        ws[f"A{i}"] = f"學生{i - 1}"
        ws[f"B{i}"] = 60 + i
    wb.save(str(p))
    return p


@pytest.fixture()
def pptx_file(tmp_path: Path) -> Path:
    from pptx import Presentation
    from pptx.util import Inches

    p = tmp_path / "sample.pptx"
    prs = Presentation()

    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "投影片一"
    slide.placeholders[1].text = "第一頁內容"

    slide2 = prs.slides.add_slide(prs.slide_layouts[1])
    slide2.shapes.title.text = "Slide Two"
    slide2.placeholders[1].text = "Second page content"

    prs.save(str(p))
    return p


# ---------------------------------------------------------------------------
# Renderer tests
# ---------------------------------------------------------------------------

class TestOfficeRenderer:
    def test_render_docx(self, docx_file: Path):
        r = OfficeRenderer(scale=1.0)
        try:
            result = r.render(docx_file, page=0)
            assert isinstance(result, RenderResult)
            assert len(result.png_bytes) > 1000
            # PNG magic bytes
            assert result.png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        finally:
            r.close_all()

    def test_render_xlsx(self, xlsx_file: Path):
        r = OfficeRenderer(scale=1.0)
        try:
            result = r.render(xlsx_file)
            assert isinstance(result, RenderResult)
            assert len(result.png_bytes) > 500
            assert result.png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        finally:
            r.close_all()

    def test_render_pptx(self, pptx_file: Path):
        r = OfficeRenderer(scale=1.0)
        try:
            result = r.render(pptx_file, page=0)
            assert isinstance(result, RenderResult)
            assert len(result.png_bytes) > 500
            assert result.png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        finally:
            r.close_all()

    def test_render_pptx_second_slide(self, pptx_file: Path):
        r = OfficeRenderer(scale=1.0)
        try:
            result = r.render(pptx_file, page=1)
            assert len(result.png_bytes) > 500
        finally:
            r.close_all()

    def test_render_missing_file(self, tmp_path: Path):
        r = OfficeRenderer()
        with pytest.raises(OfficeRenderError, match="File not found"):
            r.render(tmp_path / "nope.docx")

    def test_render_unsupported_format(self, tmp_path: Path):
        f = tmp_path / "file.txt"
        f.write_text("hello")
        r = OfficeRenderer()
        with pytest.raises(OfficeRenderError, match="Unsupported format"):
            r.render(f)

    def test_page_count_pptx(self, pptx_file: Path):
        r = OfficeRenderer()
        try:
            assert r.page_count(pptx_file) == 2
        finally:
            r.close_all()

    def test_page_count_xlsx_is_one(self, xlsx_file: Path):
        r = OfficeRenderer()
        try:
            assert r.page_count(xlsx_file) == 1
        finally:
            r.close_all()

    def test_sheet_names(self, xlsx_file: Path):
        r = OfficeRenderer()
        try:
            names = r.sheet_names(xlsx_file)
            assert "Sheet1" in names
        finally:
            r.close_all()

    def test_render_all_pages_pptx(self, pptx_file: Path):
        r = OfficeRenderer(scale=1.0)
        try:
            pages = r.render_all_pages(pptx_file)
            assert len(pages) == 2
            for p in pages:
                assert p.png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        finally:
            r.close_all()

    def test_close_releases_cache(self, docx_file: Path):
        r = OfficeRenderer()
        r.render(docx_file)
        key = str(docx_file.resolve())
        assert key in r._cache
        r.close(docx_file)
        assert key not in r._cache


# ---------------------------------------------------------------------------
# PDF conversion tests
# ---------------------------------------------------------------------------

class TestConvertToPdf:
    def _assert_pdf(self, data: bytes) -> None:
        assert data[:5] == b"%PDF-"
        assert b"%%EOF" in data[-1024:]

    def test_convert_docx_to_pdf(self, docx_file: Path):
        pdf = convert_to_pdf(docx_file, scale=1.0)
        self._assert_pdf(pdf)
        assert len(pdf) > 2000

    def test_convert_xlsx_to_pdf(self, xlsx_file: Path):
        pdf = convert_to_pdf(xlsx_file, scale=1.0)
        self._assert_pdf(pdf)
        assert len(pdf) > 1000

    def test_convert_pptx_all_slides_to_pdf(self, pptx_file: Path):
        # slide_index=None → all slides
        pdf = convert_to_pdf(pptx_file, scale=1.0, slide_index=None)
        self._assert_pdf(pdf)
        assert len(pdf) > 2000

    def test_convert_pptx_single_slide(self, pptx_file: Path):
        pdf = convert_to_pdf(pptx_file, scale=1.0, slide_index=0)
        self._assert_pdf(pdf)

    def test_detect_format(self, docx_file: Path, xlsx_file: Path, pptx_file: Path):
        assert _detect_format(docx_file) == "docx"
        assert _detect_format(xlsx_file) == "xlsx"
        assert _detect_format(pptx_file) == "pptx"

    def test_detect_format_unsupported(self, tmp_path: Path):
        f = tmp_path / "a.pdf"
        f.write_bytes(b"%PDF-1.4")
        with pytest.raises(ValueError, match="Unsupported Office format"):
            _detect_format(f)


# ---------------------------------------------------------------------------
# Package import test
# ---------------------------------------------------------------------------

def test_package_import():
    from office import (
        OfficeRenderer,
        RenderResult,
        OfficeRenderError,
        convert_to_pdf,
    )
    assert callable(convert_to_pdf)
    assert issubclass(OfficeRenderError, Exception)
