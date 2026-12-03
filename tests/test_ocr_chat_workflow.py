import io
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace

import pymupdf
from PIL import Image

from quick_sign import QuickSign
from pdf_editor_gui import PdfEditorWindow


def test_editor_ocr_uses_chinese_and_english(monkeypatch):
    calls = []
    fake = SimpleNamespace(win=None,
        advanced=SimpleNamespace(ocr_scanned_pages=lambda **kw: calls.append(kw) or 1),
        refresh_pages=lambda: None, info=SimpleNamespace(set=lambda text: None))
    monkeypatch.setattr('pdf_editor_gui.messagebox.askyesno', lambda *a, **kw: True)
    PdfEditorWindow.ocr_document(fake)
    assert calls == [{'language': 'chi_tra+eng'}]


def test_embedded_editor_ocr_uses_host_workflow():
    calls = []
    fake = SimpleNamespace(_ocr_callback=lambda: calls.append('host'))
    PdfEditorWindow.ocr_document(fake)
    assert calls == ['host']


def test_image_page_prompts_and_ocr_opens_progress_tab(tmp_path, monkeypatch):
    source = tmp_path / 'scan.pdf'
    buf = io.BytesIO()
    Image.new('RGB', (100, 100), 'white').save(buf, format='PNG')
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(source)
    doc.close()
    root = tk.Tk()
    root.withdraw()
    app = QuickSign(root, dnd_available=False)
    try:
        assert app.add_file(str(source))
        monkeypatch.setattr('quick_sign.messagebox.askyesno', lambda *a, **k: True)
        monkeypatch.setattr('quick_sign.simpledialog.askstring', lambda *a, **k: 'eng')
        calls = []
        app._workspace_async = lambda *args: calls.append(args)
        app.open_pdf_editor()
        assert app._pdf_editor is None
        assert len(calls) == 1
        assert app._ocr_progress_tab in app.tabs.tabs()
        assert '正在辨識' in app._ocr_progress_text.get()
        calls[0][2]({'pages_recognized': 1})
        root.update()
        result = app.files[app.active]
        assert result['ocr_result'] and result['unsigned_edit_document']
        assert result['suggested_save_name'] == 'scan_OCR.pdf'
        assert not hasattr(app, '_ocr_result_panel')
        output = tmp_path / 'scan_OCR.pdf'
        monkeypatch.setattr('quick_sign.filedialog.asksaveasfilename', lambda **kw: str(output))
        assert app._save_interactive(app.active)
        assert output.is_file() and source.is_file()
        app._open_chat_popup()
        root.update_idletasks()
        assert app._chat_transcript.winfo_exists()
        assert app._chat_popup.winfo_toplevel() is app._chat_popup
        app._chat_popup.destroy()
    finally:
        for item in app.files.values(): item['doc'].close()
        if app._document_workspace: app._document_workspace.close()
        root.destroy()
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()
