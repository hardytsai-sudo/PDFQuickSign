"""Tkinter preview widget for Office documents.

Renders pages/sheets/slides to PNG via betteroffice and displays them
in a scrollable canvas with zoom controls. No WebView, no external browser.
"""
from __future__ import annotations

import io
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageTk

from .renderer import (
    OfficeRenderer,
    RenderResult,
    OfficeRenderError,
)


@dataclass
class ZoomState:
    scale: float = 1.0

    def zoom_in(self) -> None:
        self.scale = min(self.scale * 1.25, 4.0)

    def zoom_out(self) -> None:
        self.scale = max(self.scale / 1.25, 0.25)


class OfficePreview(tk.Frame):
    """A drop-in Tkinter frame that displays an Office file's rendered pages.

    Usage::

        preview = OfficePreview(parent_frame)
        preview.load(path_to_file)
        preview.pack(fill=tk.BOTH, expand=True)

    The widget renders lazily: call :meth:`load` with a file path and it
    will render the first page immediately, then lazy-render subsequent
    pages as the user scrolls.
    """

    def __init__(self, parent: tk.Widget, path: str | Path | None = None, **kwargs: Any) -> None:
        super().__init__(parent, **kwargs)
        self._pages: list[RenderResult] = []
        self._photo_refs: list[ImageTk.PhotoImage] = []
        self._zoom = ZoomState()
        self._current_index: int = 0
        self._file_path: Path | None = None

        if path is not None:
            self.load(path)

        # --- Toolbar -------------------------------------------------------
        bar = tk.Frame(self)
        bar.pack(fill=tk.X, side=tk.TOP)

        self._lbl_info = tk.Label(bar, text="", anchor=tk.W)
        self._lbl_info.pack(side=tk.LEFT, padx=4)

        btn_zoom_out = tk.Button(bar, text="−", width=2, command=self._zoom_out)
        btn_zoom_out.pack(side=tk.RIGHT, padx=(2, 0))
        btn_zoom_in = tk.Button(bar, text="+", width=2, command=self._zoom_in)
        btn_zoom_in.pack(side=tk.RIGHT, padx=2)

        self._btn_prev = tk.Button(bar, text="◀", width=3, command=self._prev_page)
        self._btn_prev.pack(side=tk.RIGHT, padx=2)
        self._btn_next = tk.Button(bar, text="▶", width=3, command=self._next_page)
        self._btn_next.pack(side=tk.RIGHT, padx=2)

        # --- Canvas with scrollbars ----------------------------------------
        canvas_frame = tk.Frame(self)
        canvas_frame.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(canvas_frame, bg="#e8e8e8", highlightthickness=0)
        vsb = tk.Scrollbar(canvas_frame, orient=tk.VERTICAL, command=self.canvas.yview)
        hsb = tk.Scrollbar(canvas_frame, orient=tk.HORIZONTAL, command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        hsb.pack(side=tk.BOTTOM, fill=tk.X)

        # Mouse wheel binding (Windows/macOS)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Button-4>", self._on_mousewheel_linux)
        self.canvas.bind("<Button-5>", self._on_mousewheel_linux)

    # ------------------------------------------------------------------ load

    def load(self, path: str | Path) -> None:
        """Load and render an Office file from *path*."""
        path = Path(path)
        if not path.exists():
            raise OfficeRenderError(f"檔案不存在：{path}")

        ext = path.suffix.lower()
        if ext not in (".docx", ".xlsx", ".pptx"):
            raise OfficeRenderError(f"不支援的格式：{ext}")

        self._file_path = path
        self._current_index = 0
        self._photo_refs.clear()

        renderer = OfficeRenderer(scale=1.5)
        try:
            if ext == ".xlsx":
                # xlsx: render the first sheet (used range)
                self._pages = [renderer.render(path)]
            else:
                # docx / pptx: render all pages/slides
                self._pages = renderer.render_all_pages(path)
        finally:
            renderer.close_all()

        if not self._pages:
            raise OfficeRenderError(f"無法渲染 {path.name}")

        self._lbl_info.configure(
            text=f"{path.name}｜{len(self._pages)} 頁｜zoom {self._zoom.scale:.0%}"
        )
        self._btn_prev.configure(state=tk.DISABLED)
        self._btn_next.configure(
            state=tk.NORMAL if len(self._pages) > 1 else tk.DISABLED
        )
        self._render_current()

    # ------------------------------------------------------------- rendering

    def _render_current(self) -> None:
        """Render the current page to the canvas."""
        self.canvas.delete("all")
        if not self._pages:
            return

        page = self._pages[self._current_index]
        img = Image.open(io.BytesIO(page.png_bytes))
        # Apply zoom
        new_w = int(img.width * self._zoom.scale)
        new_h = int(img.height * self._zoom.scale)
        if (new_w, new_h) != (img.width, img.height):
            img = img.resize((new_w, new_h), Image.LANCZOS)

        photo = ImageTk.PhotoImage(img)
        # Keep a reference to prevent GC
        self._photo_refs = [photo]

        self.canvas.create_image(10, 10, anchor=tk.NW, image=photo, tags="page")
        self.canvas.configure(scrollregion=(0, 0, new_w + 20, new_h + 20))
        self.canvas.yview_moveto(0)
        self.canvas.xview_moveto(0)

        # Update nav buttons & page counter
        n = len(self._pages)
        if self._file_path:
            self._lbl_info.configure(text=f"{self._file_path.name}｜第 {self._current_index + 1}/{n} 頁｜zoom {self._zoom.scale:.0%}")
        self._btn_prev.configure(state=tk.NORMAL if self._current_index > 0 else tk.DISABLED)
        self._btn_next.configure(state=tk.NORMAL if self._current_index < n - 1 else tk.DISABLED)

    # ------------------------------------------------------------- navigation

    def _prev_page(self) -> None:
        if self._current_index > 0:
            self._current_index -= 1
            self._render_current()

    def _next_page(self) -> None:
        if self._current_index < len(self._pages) - 1:
            self._current_index += 1
            self._render_current()

    # ----------------------------------------------------------------- zoom

    def _zoom_in(self) -> None:
        self._zoom.zoom_in()
        self._update_zoom_label()
        self._render_current()

    def _zoom_out(self) -> None:
        self._zoom.zoom_out()
        self._update_zoom_label()
        self._render_current()

    def _update_zoom_label(self) -> None:
        if self._file_path:
            self._lbl_info.configure(
                text=f"{self._file_path.name}｜{len(self._pages)} 頁｜zoom {self._zoom.scale:.0%}"
            )

    # ----------------------------------------------------------- mouse wheel

    def _on_mousewheel(self, event: tk.Event) -> None:
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _on_mousewheel_linux(self, event: tk.Event) -> None:
        if event.num == 4:
            self.canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            self.canvas.yview_scroll(1, "units")
