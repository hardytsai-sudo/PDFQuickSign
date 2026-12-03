from types import SimpleNamespace
import hashlib
from io import BytesIO

import pymupdf
import pytest
from PIL import Image

from plugin_services import PluginServices


def test_page_snapshot_reads_live_content_and_rejects_stale_revision(tmp_path):
    path = tmp_path / 'doc.pdf'
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), 'first page')
    doc.new_page().insert_text((72, 72), 'second page')
    image = BytesIO()
    Image.new('RGB', (8, 8), 'blue').save(image, format='PNG')
    doc[0].insert_image(pymupdf.Rect(20, 20, 40, 40), stream=image.getvalue())
    doc[0].draw_rect(pymupdf.Rect(45, 20, 65, 40), color=(1, 0, 0))
    doc.save(path)
    item = {'doc': doc, 'page': 1, 'positions': {}}
    app = SimpleNamespace(_plugin_last_document=str(path), files={str(path): item},
                          office_files={}, _pdf_editor=None)
    service = PluginServices(app, 'demo')
    try:
        snapshot = service.read_pdf_page()
        full = service.read_pdf_snapshot()
        assert full['revision'] == hashlib.sha256(full['pdf_bytes']).hexdigest()
        assert full['revision'] == snapshot['revision'] and full['page_count'] == 2
        with pymupdf.open(stream=full['pdf_bytes'], filetype='pdf') as copy:
            assert 'first page' in copy[0].get_text() and 'second page' in copy[1].get_text()
            assert copy[0].get_images() and copy[0].get_drawings()
        assert path.read_bytes().startswith(b'%PDF-')
        assert snapshot['page'] == 1 and snapshot['page_count'] == 2
        assert 'second page' in snapshot['text']
        assert 'first page' in service.read_pdf_page(0, snapshot['revision'])['text']
        item['page'] = 0
        with pytest.raises(RuntimeError, match='頁面已變更'):
            service.read_pdf_page(expected_document_token=snapshot['document']['token'])
        item['page'] = 1
        other = tmp_path / 'other.pdf'
        doc.save(other)
        other_doc = pymupdf.open(other)
        app.files[str(other)] = {'doc': other_doc, 'page': 1, 'positions': {}}
        app._plugin_last_document = str(other)
        try:
            with pytest.raises(RuntimeError, match='已變更'):
                service.read_pdf_page(expected_document_token=snapshot['document']['token'])
        finally:
            app._plugin_last_document = str(path)
            other_doc.close()
        doc[0].insert_text((72, 110), 'unsaved edit')
        with pytest.raises(RuntimeError, match='已變更'):
            service.read_pdf_snapshot(expected_revision=full['revision'])
        with pytest.raises(RuntimeError, match='已變更'):
            service.read_pdf_page(0, snapshot['revision'])
        assert 'unsaved edit' in service.read_pdf_page(0)['text']
        with pytest.raises(ValueError, match='頁碼'):
            service.read_pdf_page(True)
        item['positions'] = {0: [{'type': 'signature'}]}
        with pytest.raises(RuntimeError, match='尚未套用'):
            service.read_pdf_snapshot()
        with pytest.raises(RuntimeError, match='尚未套用'):
            service.read_pdf_page()
        item['positions'] = {}
        app._pdf_editor = object()
        with pytest.raises(RuntimeError, match='編輯模式'):
            service.read_pdf_page()
        app._pdf_editor = None
        app._plugin_last_document = None
        with pytest.raises(RuntimeError, match='PDF 文件'):
            service.read_pdf_page()
    finally:
        service.close()
        doc.close()


def test_invocation_selection_rejects_changed_pdf_revision(tmp_path):
    path = tmp_path / 'selected.pdf'
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72,72), 'original'); doc.save(path)
    doc = pymupdf.open(path)
    item = {'doc':doc, 'page':0, 'positions':{}}
    app = SimpleNamespace(_plugin_last_document=str(path), files={str(path):item},
                          office_files={}, _pdf_editor=None)
    service = PluginServices(app, 'selection-test')
    try:
        doc[0].insert_text((72,100), 'first edit')
        snapshot = service.read_pdf_snapshot()
        context = {'document_token':snapshot['document']['token'], 'revision':snapshot['revision'],
                   'selection':{'page':0, 'coordinate_space':'display_points', 'items':[]}}
        service._set_invocation_context(context)
        result = service.get_invocation_context()
        result['selection']['items'].append('external mutation')
        assert service.get_invocation_context()['selection']['items'] == []
        doc[0].insert_text((72,130), 'second edit')
        with pytest.raises(RuntimeError, match='內容已變更'):
            service.get_invocation_context()
    finally:
        service.close(); doc.close()
