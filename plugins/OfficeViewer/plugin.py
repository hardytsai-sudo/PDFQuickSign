"""Office Viewer plugin: preview .docx/.xlsx/.pptx and convert to PDF.

Development version — uses the ``office`` package (imported via top-level
``from office...``) so the host can add the plugin root to sys.path.
"""
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:
    from .office.preview import OfficePreview
    from .office.pdf_convert import convert_to_pdf
except ImportError:
    from office.preview import OfficePreview
    from office.pdf_convert import convert_to_pdf


class Plugin:
    def __init__(self, host, parent):
        self.host = host
        self.parent = parent
        self._path: Path | None = None

        frame = ttk.Frame(parent, padding=10)
        frame.pack(fill='both', expand=True)

        # --- Toolbar -------------------------------------------------------
        bar = ttk.Frame(frame)
        bar.pack(fill='x')
        ttk.Button(bar, text='開啟 Office 文件', command=self.open_file).pack(side='left')
        ttk.Button(bar, text='匯出 PDF', command=self.export_pdf).pack(side='left', padx=4)
        self.info = ttk.Label(frame, text='尚未開啟文件。支援 .docx / .xlsx / .pptx。')
        self.info.pack(anchor='w', pady=(6, 2))

        # --- Preview widget ------------------------------------------------
        self.preview = OfficePreview(frame)
        self.preview.pack(fill='both', expand=True, pady=4)

        doc = host.current_document()
        if doc and str(doc.get('path', '')).lower().endswith(('.docx', '.xlsx', '.pptx')):
            self.open_path(doc['path'])

    # ------------------------------------------------------------------ open

    def open_file(self):
        path = filedialog.askopenfilename(
            parent=self.parent,
            title='選擇 Office 文件',
            filetypes=[('Office 文件', '*.docx *.xlsx *.pptx'), ('所有檔案', '*.*')],
        )
        if not path:
            return
        self._load(Path(path))

    def open_path(self, path):
        p = Path(path)
        if self._path is not None and self._path.resolve() == p.resolve():
            return
        self._load(p)

    def _load(self, path: Path):
        try:
            self.preview.load(path)
            self._path = path
            self.info.configure(text=f'已開啟：{path.name}')
            self.host.set_status('Office 預覽：' + path.name)
        except Exception as exc:
            messagebox.showerror('開啟失敗', str(exc), parent=self.parent)

    # -------------------------------------------------------------- export

    def export_pdf(self):
        if self._path is None:
            messagebox.showinfo('匯出 PDF', '請先開啟 Office 文件。', parent=self.parent)
            return
        out = filedialog.asksaveasfilename(
            parent=self.parent,
            defaultextension='.pdf',
            initialfile=self._path.stem + '.pdf',
            filetypes=[('PDF', '*.pdf')],
        )
        if not out:
            return
        try:
            data = convert_to_pdf(self._path)
            Path(out).write_bytes(data)
            self.host.set_status('已匯出 PDF：' + Path(out).name)
            messagebox.showinfo('匯出完成', f'PDF 已儲存至\n{out}', parent=self.parent)
        except Exception as exc:
            messagebox.showerror('匯出失敗', str(exc), parent=self.parent)

    # -------------------------------------------------------------- close

    def host_file_actions(self):
        return {'open': self.open_file, 'save': self.export_pdf}

    def can_close(self):
        return True

    def close(self):
        self.preview.destroy()


def create_plugin(host, parent):
    return Plugin(host, parent)
