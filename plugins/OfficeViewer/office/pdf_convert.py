"""Office→PDF conversion using ReportLab (BSD license).

Pipeline: betteroffice render_png → Pillow PNG bytes → ReportLab canvas.
No PyMuPDF (AGPL), no system Office/LibreOffice required.
"""
from __future__ import annotations

import io
from pathlib import Path

from .renderer import OfficeRenderer, RenderResult, OfficeRenderError


def _png_to_pdf(png_bytes: bytes, page_width_pt: float = 595.0) -> bytes:
    """Convert a single PNG to a one-page PDF using ReportLab.

    The image is scaled to fit *page_width_pt* (A4 width by default)
    while preserving aspect ratio.
    """
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen import canvas as _canvas
    from reportlab.lib.utils import ImageReader

    reader = ImageReader(io.BytesIO(png_bytes))
    w_px, h_px = reader.getSize()

    # Fit to A4 portrait; switch to landscape if image is wider than tall.
    page_w, page_h = A4
    if w_px > h_px:
        page_w, page_h = landscape(A4)

    margin = 24.0  # pt
    avail_w = page_w - 2 * margin
    avail_h = page_h - 2 * margin

    scale = min(avail_w / w_px, avail_h / h_px)
    draw_w = w_px * scale
    draw_h = h_px * scale

    buf = io.BytesIO()
    c = _canvas.Canvas(buf, pagesize=(page_w, page_h))
    x = (page_w - draw_w) / 2.0
    y = (page_h - draw_h) / 2.0
    c.drawImage(ImageReader(io.BytesIO(png_bytes)), x, y, width=draw_w, height=draw_h)
    c.showPage()
    c.save()
    return buf.getvalue()


def convert_to_pdf(
    src: Path | str,
    *,
    scale: float = 2.0,
    sheet: str | int | None = None,
    slide_index: int | None = None,
) -> bytes:
    """Convert an Office file to PDF bytes.

    Parameters
    ----------
    src : path to .docx / .xlsx / .pptx
    scale : render scale (2.0 ≈ 144 dpi on a 72-dpi page)
    sheet : xlsx sheet name or index (default: first/active sheet)
    slide_index : pptx slide index (default: 0).  For multi-slide
        presentations, pass ``None`` to render **all** slides into a
        multi-page PDF.

    Returns
    -------
    bytes : complete PDF file content
    """
    src = Path(src)
    fmt = _detect_format(src)

    if fmt == "pptx" and slide_index is None:
        return _convert_pptx_all(src, scale=scale)
    if fmt == "docx":
        # docx renders per-page; render every page into a multi-page PDF.
        return _convert_docx_all(src, scale=scale)

    renderer = OfficeRenderer(scale=scale)
    try:
        if fmt == "xlsx" and sheet is not None:
            # Render a specific sheet by name or index.
            names = renderer.sheet_names(src)
            idx = sheet if isinstance(sheet, int) else names.index(sheet)
            result = renderer.render(src, page=0)  # xlsx renders first sheet
            # For now the renderer always uses the first sheet; extend later.
        else:
            page = slide_index if (fmt == "pptx" and slide_index is not None) else 0
            result = renderer.render(src, page=page)
    finally:
        renderer.close_all()
    return _png_to_pdf(result.png_bytes)


def _convert_docx_all(src: Path, *, scale: float = 2.0) -> bytes:
    """Render every page of a docx into a multi-page PDF."""
    renderer = OfficeRenderer(scale=scale)
    try:
        results = renderer.render_all_pages(src)
    finally:
        renderer.close_all()
    pngs = [r.png_bytes for r in results]
    return _multi_png_to_pdf(pngs)


def _convert_pptx_all(src: Path, *, scale: float = 2.0) -> bytes:
    """Render every slide of a pptx into a multi-page PDF."""
    renderer = OfficeRenderer(scale=scale)
    try:
        results = renderer.render_all_pages(src)
    finally:
        renderer.close_all()
    pngs = [r.png_bytes for r in results]
    return _multi_png_to_pdf(pngs)


def _multi_png_to_pdf(png_list: list[bytes]) -> bytes:
    """Assemble multiple PNGs into a multi-page PDF (one image per page)."""
    from PIL import Image
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen import canvas as _canvas
    from reportlab.lib.utils import ImageReader

    buf = io.BytesIO()
    c = _canvas.Canvas(buf)
    margin = 24.0

    for png_bytes in png_list:
        img = Image.open(io.BytesIO(png_bytes))
        w_px, h_px = img.size
        page_w, page_h = A4
        if w_px > h_px:
            page_w, page_h = landscape(A4)
        c.setPageSize((page_w, page_h))

        avail_w = page_w - 2 * margin
        avail_h = page_h - 2 * margin
        s = min(avail_w / w_px, avail_h / h_px)
        dw, dh = w_px * s, h_px * s
        x = (page_w - dw) / 2.0
        y = (page_h - dh) / 2.0
        c.drawImage(ImageReader(io.BytesIO(png_bytes)), x, y, width=dw, height=dh)
        c.showPage()

    c.save()
    return buf.getvalue()


def _detect_format(src: Path) -> str:
    suffix = src.suffix.lower()
    if suffix == ".docx":
        return "docx"
    if suffix == ".xlsx":
        return "xlsx"
    if suffix in (".pptx", ".ppt"):
        return "pptx"
    raise ValueError(f"Unsupported Office format: {suffix!r}")
