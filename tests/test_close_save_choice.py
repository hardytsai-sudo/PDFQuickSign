from types import SimpleNamespace

from quick_sign import QuickSign
from pdf_editor_gui import PdfEditorWindow


def test_close_cancel_no_and_yes(monkeypatch):
    item = {'saved': False, 'positions': {}, 'rotation_dirty': True, 'display_name': 'test.pdf'}
    app = SimpleNamespace(files={'p': item}, root=None, _save_interactive=lambda path: path == 'p')
    for answer, expected in ((None, False), (False, True), (True, True)):
        monkeypatch.setattr('quick_sign.messagebox.askyesnocancel', lambda *args, value=answer, **kwargs: value)
        assert QuickSign._confirm_save_document(app, 'p') is expected
    app._save_interactive = lambda path: False
    monkeypatch.setattr('quick_sign.messagebox.askyesnocancel', lambda *args, **kwargs: True)
    assert QuickSign._confirm_save_document(app, 'p') is False


def test_editor_close_cancel_keeps_inline_and_yes_applies(monkeypatch):
    events = []
    editor = SimpleNamespace(_inline=object(), session=SimpleNamespace(dirty=True), win=None,
        _cancel_inline=lambda: events.append('discard'),
        _close_editor=lambda: events.append('close'),
        save_for_signing=lambda: events.append('apply') or True)
    monkeypatch.setattr('pdf_editor_gui.messagebox.askyesnocancel', lambda *a, **kw: None)
    assert PdfEditorWindow.close(editor) is False and not events
    monkeypatch.setattr('pdf_editor_gui.messagebox.askyesnocancel', lambda *a, **kw: True)
    assert PdfEditorWindow.close(editor) is True and events == ['apply']
    events.clear()
    monkeypatch.setattr('pdf_editor_gui.messagebox.askyesnocancel', lambda *a, **kw: False)
    assert PdfEditorWindow.close(editor) is True and events == ['discard', 'close']
