import threading
import tkinter as tk

import pymupdf

from plugin_services import PluginServices
from quick_sign import QuickSign


def test_command_service_receives_switch_close_and_cancels_stale_job(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    paths = [tmp_path / 'one.pdf', tmp_path / 'two.pdf']
    for path in paths:
        with pymupdf.open() as doc:
            doc.new_page(); doc.save(path)
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'event-test')
    ready = threading.Event(); release = threading.Event(); observed = []
    try:
        for path in paths: assert app.add_file(str(path))
        app.tabs.select(app.files[str(paths[0])]['tab']); app.on_tab()
        service.subscribe('document_changed', lambda doc: observed.append(doc['path'] if doc else None))
        app._plugin_command_runs['event-test'] = {'service':service}
        token = service.current_document()['token']
        def work(cancel):
            ready.set(); release.wait(5); return 'stale'
        job = service.run_background(work, lambda result: None, lambda error: None, document_token=token)
        assert ready.wait(3)
        app.tabs.select(app.files[str(paths[1])]['tab']); app.on_tab()
        assert observed == [str(paths[1])]
        assert service._jobs[job][0].is_set()
        app.on_tab()
        assert observed == [str(paths[1])]
        monkeypatch.setattr(app, '_confirm_save_document', lambda path: True)
        assert app.close_tab(app.tabs.index(app.files[str(paths[0])]['tab']))
        assert app.close_tab(app.tabs.index(app.files[str(paths[1])]['tab']))
        assert observed[-1] is None
    finally:
        release.set()
        for thread in threading.enumerate():
            if thread.name == 'PDFQS-plugin-event-test': thread.join(3)
        app._plugin_command_runs.pop('event-test', None)
        service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_page_and_repeated_rotation_notify_and_cancel(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    source = tmp_path / 'two-pages.pdf'
    with pymupdf.open() as doc:
        doc.new_page(); doc.new_page(); doc.save(source)
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'event-page-test')
    observed = []; cancelled = threading.Event()
    try:
        assert app.add_file(str(source)); app.on_tab()
        service.subscribe('document_changed', lambda doc: observed.append(doc['token'] if doc else None))
        app._plugin_command_runs['event-page-test'] = {'service':service}
        app._notify_plugin_document_changed()
        original = service.current_document()['token']
        service._jobs['pending'] = (cancelled, original, None, None, None, None)
        app.change_page(1); root.update_idletasks()
        assert cancelled.is_set() and service.current_document()['token'] != original
        before = service.current_document()['token']
        app.rotate_page(90); root.update_idletasks()
        after = service.current_document()['token']
        app.rotate_page(90); root.update_idletasks()
        assert len({before, after, service.current_document()['token']}) == 3
        assert observed[-1] == service.current_document()['token']
    finally:
        app._plugin_command_runs.pop('event-page-test', None)
        service._jobs.clear(); service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_page_transfer_updates_current_document_reference(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    paths = [tmp_path / 'source.pdf', tmp_path / 'target.pdf']
    for path in paths:
        with pymupdf.open() as doc:
            doc.new_page(); doc.save(path)
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'event-transfer-test')
    observed = []
    try:
        for path in paths: assert app.add_file(str(path))
        app.tabs.select(app.files[str(paths[1])]['tab']); app.on_tab()
        service.subscribe('document_changed', lambda doc: observed.append(doc))
        app._plugin_command_runs['event-transfer-test'] = {'service':service}
        _, new_target = app._transfer_open_pdf_page(str(paths[0]), str(paths[1]), 0, 1)
        root.update_idletasks()
        assert service.current_document()['path'] == new_target
        assert observed[-1]['path'] == new_target
        assert service.read_pdf_snapshot()['page_count'] == 2
    finally:
        app._plugin_command_runs.pop('event-transfer-test', None)
        service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()
