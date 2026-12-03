import tkinter as tk

import pymupdf
import pytest

from quick_sign import QuickSign


def create_pdf(path, text):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), text)
        doc.save(path)


def test_merge_and_save_preserves_pages_source_and_visible_filename(tmp_path, monkeypatch):
    first, second = tmp_path / 'first.pdf', tmp_path / 'second.pdf'
    create_pdf(first, 'FIRST')
    create_pdf(second, 'SECOND')
    original = second.read_bytes()
    root = tk.Tk()
    root.withdraw()
    app = QuickSign(root, dnd_available=False)
    try:
        app.output_dir.set(str(tmp_path / 'output'))
        assert app.add_file(str(first)) and app.add_file(str(second))
        _, merged = app._transfer_open_pdf_page(str(first), str(second), 0, 1)
        assert app.save_one(merged) is None
        output = app.last_saved[merged]
        assert 'second_已編輯_' in output
        with pymupdf.open(output) as doc:
            assert len(doc) == 2
            assert 'SECOND' in doc[0].get_text()
            assert 'FIRST' in doc[1].get_text()
        assert second.read_bytes() == original
        app.files[merged]['saved'] = False
        monkeypatch.setattr('quick_sign.filedialog.asksaveasfilename', lambda **kw: '')
        assert app._save_edited_interactive(merged) is False
        assert second.read_bytes() == original and not app.files[merged]['saved']
        monkeypatch.setattr('quick_sign.filedialog.asksaveasfilename', lambda **kw: str(second))
        monkeypatch.setattr('quick_sign.messagebox.askyesno', lambda *args, **kw: False)
        assert app._save_edited_interactive(merged) is False
        assert second.read_bytes() == original and not app.files[merged]['saved']
        monkeypatch.setattr('quick_sign.messagebox.askyesno', lambda *args, **kw: True)
        with monkeypatch.context() as failure:
            failure.setattr('quick_sign.os.replace', lambda *args: (_ for _ in ()).throw(PermissionError('locked')))
            with pytest.raises(PermissionError):
                app._save_edited_interactive(merged)
        assert second.read_bytes() == original and not app.files[merged]['saved']
        assert app._save_edited_interactive(merged)
        backups = list(tmp_path.glob('second.pdf.before-edit-*.bak'))
        assert len(backups) == 2 and all(backup.read_bytes() == original for backup in backups)
        with pymupdf.open(second) as doc:
            assert len(doc) == 2
            assert 'FIRST' in doc[1].get_text()
        app.files[str(first)]['doc'][0].set_rotation(90)
        app.files[str(first)]['rotation_dirty'] = True
        monkeypatch.setattr('quick_sign.filedialog.asksaveasfilename', lambda **kw: str(first))
        assert app._save_edited_interactive(str(first))
        assert app.files[str(first)]['doc'][0].rotation == 90
        assert len(list(tmp_path.glob('first.pdf.before-edit-*.bak'))) == 1
    finally:
        for item in app.files.values(): item['doc'].close()
        root.destroy()
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()
