"""Office Viewer plugin: render .docx/.xlsx/.pptx to PNG and convert to PDF.

Uses betteroffice (Rust engine, Apache-2.0) for rendering and ReportLab
(BSD) for PDF assembly. No system Office or LibreOffice required.
"""
from __future__ import annotations

from .renderer import (
    OfficeRenderer,
    RenderResult,
    SheetInfo,
    OfficeRenderError,
)
from .pdf_convert import convert_to_pdf
from .preview import OfficePreview, ZoomState

__all__ = [
    "OfficeRenderer",
    "RenderResult",
    "SheetInfo",
    "OfficeRenderError",
    "convert_to_pdf",
    "OfficePreview",
    "ZoomState",
]
