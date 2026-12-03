import os
import tkinter as tk

import pymupdf
import pytest

from plugin_services import PluginServices
from quick_sign import QuickSign


def make_pdf(path, text):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72,72), text); doc.save(path)


def test_multi_source_result_checks_every_snapshot_and_active_document(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    first, second, output = [tmp_path / name for name in ('first.pdf','second.pdf','result.pdf')]
    for path in (first, second, output): make_pdf(path, path.stem)
    originals = {path:path.read_bytes() for path in (first, second)}
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'multi-result-test')
    try:
        assert app.add_file(str(first)) and app.add_file(str(second)); app.on_tab()
        first_doc = app.files[str(first)]['doc']
        first_doc[0].insert_text((72,100), 'before snapshot')
        documents = service.list_open_documents()
        snapshots = service.read_open_pdf_snapshots(documents)
        sources = [{'path':item['document']['path'], 'token':item['document']['token'],
                    'revision':item['revision']} for item in snapshots]
        active = service.current_document()['token']
        first_doc[0].insert_text((72,130), 'later change')
        with pytest.raises(RuntimeError, match='內容已變更'):
            service.open_pdf_result_for_sources(output, sources, active)
        assert str(output) not in app.files
        snapshots = service.read_open_pdf_snapshots(service.list_open_documents())
        sources = [{'path':item['document']['path'], 'token':item['document']['token'],
                    'revision':item['revision']} for item in snapshots]
        link = tmp_path / 'link.pdf'; os.link(first, link)
        with pytest.raises(ValueError, match='新檔案'):
            service.open_pdf_result_for_sources(link, sources, active)
        app.tabs.select(app.files[str(first)]['tab']); app.on_tab()
        with pytest.raises(RuntimeError, match='目前文件已變更'):
            service.open_pdf_result_for_sources(output, sources, active)
        app.tabs.select(app.files[str(second)]['tab']); app.on_tab()
        assert service.open_pdf_result_for_sources(output, sources, active)
        assert str(output) in app.files and all(path.read_bytes() == raw for path, raw in originals.items())
    finally:
        service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_multi_source_bytes_result_rejects_stale_and_opens_unsaved_copy(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    first, second, result = [tmp_path / name for name in ('first.pdf','second.pdf','output.pdf')]
    for path in (first, second, result): make_pdf(path, path.stem)
    original = {path:path.read_bytes() for path in (first, second)}
    output = result.read_bytes()
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'multi-bytes-test')
    try:
        assert app.add_file(str(first)) and app.add_file(str(second)); app.on_tab()
        def sources():
            return [{'path':item['document']['path'], 'token':item['document']['token'],
                     'revision':item['revision']} for item in
                    service.read_open_pdf_snapshots(service.list_open_documents())]
        captured = sources(); active = service.current_document()['token']
        app.files[str(first)]['doc'][0].insert_text((72,120), 'changed later')
        with pytest.raises(RuntimeError, match='變更'):
            service.open_pdf_bytes_result_for_sources(output, captured, active)
        assert len(app.files) == 2
        captured = sources()
        verify = service._verify_pdf_result_sources
        calls = []
        def change_during_validation(*args):
            calls.append(None)
            if len(calls) == 2:
                app.files[str(first)]['doc'][0].insert_text((72,150), 'another change')
            return verify(*args)
        monkeypatch.setattr(service, '_verify_pdf_result_sources', change_during_validation)
        with pytest.raises(RuntimeError, match='變更'):
            service.open_pdf_bytes_result_for_sources(output, captured, active)
        assert len(app.files) == 2 and not os.listdir(app.editor_cache.name)
        monkeypatch.setattr(service, '_verify_pdf_result_sources', verify)
        captured = sources()
        receipt = service.open_pdf_bytes_result_for_sources(output, captured, active)
        item = app.files[receipt['path']]
        assert item['unsigned_edit_document'] and not item['saved']
        assert item['origin_path'] == str(first)
        assert all(path.read_bytes() == raw for path, raw in original.items())
        assert open(receipt['path'], 'rb').read() == output
    finally:
        service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()
