import tkinter as tk

import pymupdf
import pytest

from plugin_services import PluginServices
from quick_sign import QuickSign


def test_snapshot_uses_selected_host_document_and_blocks_pending_signature(tmp_path):
    paths = []
    for name in ('one', 'two'):
        path = tmp_path / (name + '.pdf')
        with pymupdf.open() as doc:
            doc.new_page().insert_text((72, 72), name)
            doc.save(path)
        paths.append(path)
    root = tk.Tk(); root.withdraw()
    app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'snapshot-test')
    try:
        assert app.add_file(str(paths[0]))
        app.on_tab()
        first = service.read_pdf_page()
        assert 'one' in first['text']
        assert app.add_file(str(paths[1]))
        app.on_tab()
        assert 'two' in service.read_pdf_page()['text']
        with pytest.raises(RuntimeError, match='已變更'):
            service.read_pdf_page(expected_document_token=first['document']['token'])
        app.files[str(paths[1])]['positions'] = {0: [{'type': 'signature'}]}
        with pytest.raises(RuntimeError, match='尚未套用'):
            service.read_pdf_page()
    finally:
        service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy()
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()
