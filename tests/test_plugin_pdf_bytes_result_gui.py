import hashlib
import os
from pathlib import Path
import tkinter as tk

import pymupdf
import pytest

from plugin_services import PluginServices
from quick_sign import QuickSign


def pdf_bytes(text):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72,72), text)
        return doc.tobytes()


def test_bytes_result_is_unsaved_working_copy_and_never_overwrites_source(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    source = tmp_path / 'source.pdf'; source.write_bytes(pdf_bytes('original'))
    original = source.read_bytes(); result_bytes = pdf_bytes('plugin result')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'result-test')
    try:
        assert app.add_file(str(source)); app.on_tab()
        snap = service.read_pdf_snapshot(); token = snap['document']['token']
        result = service.open_pdf_bytes_result(result_bytes, token, snap['revision'])
        path = result['path']; item = app.files[path]
        assert os.path.commonpath((path, app.editor_cache.name)) == app.editor_cache.name
        assert Path(path).read_bytes() == result_bytes and result['sha256'] == hashlib.sha256(result_bytes).hexdigest()
        assert item['unsigned_edit_document'] and not item['saved']
        assert item['origin_path'] == str(source) and item['suggested_save_name'] == 'source_外掛結果.pdf'
        assert source.read_bytes() == original
        monkeypatch.setattr('quick_sign.messagebox.askyesnocancel', lambda *a, **k:None)
        assert not app.close_tab(app.tabs.index(item['tab'])) and path in app.files
        monkeypatch.setattr('quick_sign.messagebox.askyesnocancel', lambda *a, **k:False)
        assert app.close_tab(app.tabs.index(item['tab'])) and source.read_bytes() == original
    finally:
        service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_bytes_result_rejects_stale_source_and_invalid_output(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    source = tmp_path / 'source.pdf'; source.write_bytes(pdf_bytes('original'))
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'result-test')
    try:
        assert app.add_file(str(source)); app.on_tab()
        snap = service.read_pdf_snapshot(); token = snap['document']['token']
        before = set(os.listdir(app.editor_cache.name))
        with pytest.raises(ValueError): service.open_pdf_bytes_result(b'not-a-pdf', token, snap['revision'])
        app.files[str(source)]['doc'][0].insert_text((72,100), 'changed')
        with pytest.raises(RuntimeError, match='變更'):
            service.open_pdf_bytes_result(pdf_bytes('output'), token, snap['revision'])
        assert set(os.listdir(app.editor_cache.name)) == before and len(app.files) == 1
    finally:
        service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_signed_result_is_not_treated_as_unsigned_working_copy(tmp_path, monkeypatch):
    pytest.importorskip('pyhanko')
    from test_plugin_binary_service_gui import make_signed_pdf
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    signed = make_signed_pdf(tmp_path).read_bytes()
    source = tmp_path / 'source.pdf'; source.write_bytes(pdf_bytes('source'))
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'result-test')
    try:
        assert app.add_file(str(source)); app.on_tab()
        snap = service.read_pdf_snapshot()
        before = set(os.listdir(app.editor_cache.name))
        with pytest.raises(ValueError, match='簽章'):
            service.open_pdf_bytes_result(signed, snap['document']['token'], snap['revision'])
        assert len(app.files) == 1 and set(os.listdir(app.editor_cache.name)) == before
    finally:
        service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_evidence_result_is_not_treated_as_unsigned_working_copy(tmp_path, monkeypatch):
    from signoff_v2 import EMBEDDED_NAME
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    source = tmp_path / 'source.pdf'; source.write_bytes(pdf_bytes('source'))
    with pymupdf.open() as doc:
        doc.new_page(); doc.embfile_add(EMBEDDED_NAME, b'{}'); result = doc.tobytes()
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'result-test')
    try:
        assert app.add_file(str(source)); app.on_tab()
        snap = service.read_pdf_snapshot()
        with pytest.raises(ValueError, match='簽署證據'):
            service.open_pdf_bytes_result(result, snap['document']['token'], snap['revision'])
        assert len(app.files) == 1 and not os.listdir(app.editor_cache.name)
    finally:
        service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()
