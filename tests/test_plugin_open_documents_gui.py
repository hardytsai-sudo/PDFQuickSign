import tkinter as tk

import pymupdf
import pytest

from plugin_services import PluginServices
from quick_sign import QuickSign


def test_list_and_select_open_documents_with_stale_protection(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    paths = [tmp_path / 'one.pdf', tmp_path / 'two.pdf']
    for path in paths:
        with pymupdf.open() as doc:
            doc.new_page().insert_text((72, 72), path.stem)
            doc.save(path)
    root = tk.Tk(); root.withdraw()
    app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'multi-document-test')
    try:
        for path in paths:
            assert app.add_file(str(path))
        app.on_tab()
        documents = service.list_open_documents()
        assert {item['path'] for item in documents} == {str(p) for p in paths}
        assert sum(item['selected'] for item in documents) == 1
        first = next(item for item in documents if item['path'] == str(paths[0]))
        selected = service.select_open_document(first['path'], first['token'])
        assert selected['path'] == str(paths[0])
        assert 'one' in service.read_pdf_page(expected_document_token=selected['token'])['text']
        app.files[str(paths[1])]['page'] = 1
        second = next(item for item in documents if item['path'] == str(paths[1]))
        with pytest.raises(RuntimeError, match='關閉或變更'):
            service.select_open_document(second['path'], second['token'])
        assert service.current_document()['path'] == str(paths[0])
        app._pdf_editor = object()
        with pytest.raises(RuntimeError, match='編輯模式'):
            service.select_open_document(first['path'], first['token'])
        app._pdf_editor = None
        with pytest.raises(ValueError):
            service.select_open_document(first['path'], '')
    finally:
        service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_read_multiple_open_pdf_snapshots_without_switching(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    paths = [tmp_path / 'first.pdf', tmp_path / 'second.pdf']
    for path in paths:
        with pymupdf.open() as doc:
            doc.new_page().insert_text((72,72), path.stem); doc.save(path)
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'multi-snapshot-test')
    try:
        for path in paths: assert app.add_file(str(path))
        app.on_tab(); selected = app.tabs.select()
        app.files[str(paths[0])]['doc'][0].insert_text((72, 110), 'unsaved-content')
        requested = service.list_open_documents()
        snapshots = service.read_open_pdf_snapshots(requested)
        assert app.tabs.select() == selected and len(snapshots) == 2
        with pymupdf.open(stream=snapshots[0]['pdf_bytes'], filetype='pdf') as doc:
            assert 'first' in doc[0].get_text() and 'unsaved-content' in doc[0].get_text()
        with pymupdf.open(stream=snapshots[1]['pdf_bytes'], filetype='pdf') as doc:
            assert 'second' in doc[0].get_text()
        with pytest.raises(ValueError, match='重複'):
            service.read_open_pdf_snapshots([requested[0], requested[0]])
        app.files[str(paths[0])]['page'] = 99
        with pytest.raises(RuntimeError, match='已關閉或變更'):
            service.read_open_pdf_snapshots(requested)
        app.files[str(paths[0])]['page'] = 0
        requested = service.list_open_documents()
        app.files[str(paths[1])]['positions'] = {0:[{'type':'signature'}]}
        with pytest.raises(RuntimeError, match='已關閉或變更|尚未套用'):
            service.read_open_pdf_snapshots(requested)
        assert app.tabs.select() == selected
    finally:
        service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()
