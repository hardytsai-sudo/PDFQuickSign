"""Office file renderer: wraps betteroffice for docx/xlsx/pptx PNG rendering.

All rendering is self-contained — no system Office or LibreOffice required.
betteroffice ships pre-built wheels with embedded CJK fonts.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class RenderResult:
    """Result of a single render call."""
    png_bytes: bytes
    width: int = 0
    height: int = 0
    page_count: int = 1
    warnings: list[str] = field(default_factory=list)


@dataclass
class SheetInfo:
    """Metadata about an xlsx sheet."""
    name: str
    row_count: int = 0
    col_count: int = 0


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class OfficeRenderError(Exception):
    """Raised when rendering fails (unsupported format, corrupt file, etc.)."""


# ---------------------------------------------------------------------------
# Renderer
# ---------------------------------------------------------------------------

class OfficeRenderer:
    """Renders .docx / .xlsx / .pptx files to PNG bytes.

    Usage::

        renderer = OfficeRenderer()
        result = renderer.render("report.docx")
        # result.png_bytes -> raw PNG data
        # result.page_count -> number of pages (docx/pptx) or 1 (xlsx)

    For multi-page documents, call ``render_page(index)`` to get a specific page.
    """

    SUPPORTED_EXTENSIONS = {".docx", ".xlsx", ".pptx"}

    def __init__(self, scale: float = 2.0) -> None:
        self._scale = scale
        self._cache: dict[str, Any] = {}  # path_str -> opened document object

    # ------------------------------------------------------------------ open

    def _open(self, path: Path):
        """Open a document with the appropriate betteroffice module."""
        key = str(path.resolve())
        if key in self._cache:
            return self._cache[key]

        ext = path.suffix.lower()
        if ext == ".docx":
            from betteroffice_docx import Document as BoDoc
            doc = BoDoc.open_path(str(path))
        elif ext == ".xlsx":
            from betteroffice_xlsx import Workbook as BoXl
            doc = BoXl.open_path(str(path))
        elif ext == ".pptx":
            from betteroffice_pptx import Presentation as BoPpt
            doc = BoPpt.open_path(str(path))
        else:
            raise OfficeRenderError(f"Unsupported format: {ext}")

        self._cache[key] = doc
        return doc

    def close(self, path: Path) -> None:
        """Release cached document for *path*."""
        key = str(path.resolve())
        self._cache.pop(key, None)

    def close_all(self) -> None:
        """Release all cached documents."""
        self._cache.clear()

    # --------------------------------------------------------------- render

    def render(self, path: Path | str, page: int = 0) -> RenderResult:
        """Render the first (or *page*-th) page/sheet/slide to PNG.

        - docx: renders page *page* (0-based)
        - xlsx: renders the active/first sheet, used range
        - pptx: renders slide *page* (0-based)
        """
        path = Path(path)
        if not path.exists():
            raise OfficeRenderError(f"File not found: {path}")

        ext = path.suffix.lower()
        if ext not in self.SUPPORTED_EXTENSIONS:
            raise OfficeRenderError(
                f"Unsupported format '{ext}'. "
                f"Supported: {', '.join(sorted(self.SUPPORTED_EXTENSIONS))}"
            )

        doc = self._open(path)
        try:
            if ext == ".docx":
                return self._render_docx(doc, page)
            elif ext == ".xlsx":
                return self._render_xlsx(doc)
            else:  # .pptx
                return self._render_pptx(doc, page)
        except OfficeRenderError:
            raise
        except Exception as exc:
            raise OfficeRenderError(f"Render failed for {path.name}: {exc}") from exc

    def render_all_pages(self, path: Path | str) -> list[RenderResult]:
        """Render every page/slide of a docx or pptx. For xlsx returns [single]."""
        path = Path(path)
        ext = path.suffix.lower()
        if ext == ".xlsx":
            return [self.render(path)]

        count = self.page_count(path)
        results: list[RenderResult] = []
        for i in range(count):
            try:
                results.append(self.render(path, page=i))
            except OfficeRenderError:
                break
        return results

    # ----------------------------------------------------------- page count

    def page_count(self, path: Path | str) -> int:
        """Return the number of pages (docx), slides (pptx), or 1 (xlsx)."""
        path = Path(path)
        doc = self._open(path)
        ext = path.suffix.lower()

        if ext == ".docx":
            sections = doc.sections()
            # betteroffice doesn't expose a direct page count; estimate from
            # section paragraph counts. For rendering we try pages until error.
            # Return a conservative upper bound.
            total_paras = sum(len(s.paragraphs) for s in sections)
            return max(1, (total_paras // 30) + 1)

        elif ext == ".pptx":
            count = getattr(doc, "slide_count", None)
            if isinstance(count, int):
                return max(1, count)
            if callable(count):
                return max(1, count())
            return 1

        else:  # xlsx
            return 1

    def sheet_names(self, path: Path | str) -> list[str]:
        """Return sheet names for an xlsx file."""
        path = Path(path)
        doc = self._open(path)
        ext = path.suffix.lower()
        if ext != ".xlsx":
            raise OfficeRenderError("sheet_names() is only valid for .xlsx")
        return list(doc.sheet_names)

    # ------------------------------------------------------- private render

    @staticmethod
    def _extract_png(png) -> tuple[bytes, int, int]:
        """Extract (bytes, width, height) from a betteroffice Png object."""
        data = png.bytes if hasattr(png, "bytes") else bytes(png)
        w = getattr(png, "width", 0) or 0
        h = getattr(png, "height", 0) or 0
        return data, w, h

    def _render_docx(self, doc, page: int) -> RenderResult:
        png = doc.render_png({"page": page}, scale=self._scale)
        data, w, h = self._extract_png(png)
        return RenderResult(
            png_bytes=data, width=w, height=h, page_count=1,
            warnings=list(doc.warnings) if hasattr(doc, "warnings") else [],
        )

    def _render_xlsx(self, doc) -> RenderResult:
        # Use the first sheet's used range
        sheets = doc.sheet_names
        if not sheets:
            raise OfficeRenderError("Workbook has no sheets")
        png = doc.render_png(
            {"sheet": sheets[0], "range": "used"}, scale=self._scale
        )
        data, w, h = self._extract_png(png)
        return RenderResult(
            png_bytes=data, width=w, height=h, page_count=1,
        )

    def _render_pptx(self, doc, slide: int) -> RenderResult:
        png = doc.render_png({"slide": slide}, scale=self._scale)
        data, w, h = self._extract_png(png)
        return RenderResult(
            png_bytes=data, width=w, height=h, page_count=1,
        )
