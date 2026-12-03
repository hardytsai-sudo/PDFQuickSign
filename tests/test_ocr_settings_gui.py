import json
import tkinter as tk

from quick_sign import QuickSign


def test_settings_persist_selected_ai_ocr_engine(tmp_path, monkeypatch):
    path = tmp_path / 'integrations.json'
    monkeypatch.setattr('document_workspace._settings_path', lambda: path)
    monkeypatch.setattr('quick_sign.messagebox.showinfo', lambda *a, **kw: None)
    root = tk.Tk(); root.withdraw()
    app = QuickSign(root, dnd_available=False)
    try:
        app._ocr_engine_choice.set('AI PC MinerU 版面輔助')
        app._save_integration_settings()
        assert json.loads(path.read_text(encoding='utf-8'))['ocr_engine'] == 'mineru'
    finally:
        root.destroy()
        app.attachment_cache.cleanup(); app.editor_cache.cleanup()
