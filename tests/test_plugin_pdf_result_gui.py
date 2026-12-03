import os
import tkinter as tk

import pymupdf
import pytest

from plugin_services import PluginServices
from quick_sign import QuickSign


def create_pdf(path, text):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), text)
        doc.save(path)


def test_result_opens_only_for_current_unchanged_pdf(tmp_path):
    source=tmp_path/'source.pdf';other=tmp_path/'other.pdf';result=tmp_path/'result.pdf'
    for path,text in ((source,'source'),(other,'other'),(result,'result')):create_pdf(path,text)
    source_bytes=source.read_bytes()
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    service=PluginServices(app,'result-test')
    try:
        assert app.add_file(str(source));app.on_tab()
        snapshot=service.read_pdf_page();token=snapshot['document']['token'];revision=snapshot['revision']
        with pytest.raises(ValueError,match='新檔案'):
            service.open_pdf_result(source,token,revision)
        hardlink=tmp_path/'hardlink.pdf';os.link(source,hardlink)
        with pytest.raises(ValueError,match='新檔案'):
            service.open_pdf_result(hardlink,token,revision)
        broken=tmp_path/'broken.pdf';broken.write_bytes(b'%PDF-invalid')
        with pytest.raises(ValueError):service.open_pdf_result(broken,token,revision)
        assert app.add_file(str(other));app.on_tab()
        with pytest.raises(RuntimeError,match='已變更'):
            service.open_pdf_result(result,token,revision)
        app.tabs.select(app.files[str(source)]['tab']);app.on_tab()
        assert app._plugin_last_document==str(source)
        app.tabs.select(app.files[str(other)]['tab'])
        assert app._plugin_last_document==str(source)
        with pytest.raises(RuntimeError,match='選取的文件已變更'):
            service.open_pdf_result(result,token,revision)
        app.tabs.select(app.files[str(source)]['tab']);app.on_tab()
        source_doc=app.files[str(source)]['doc']
        source_doc[0].insert_text((72,120),'unsaved')
        with pytest.raises(RuntimeError,match='已變更'):
            service.open_pdf_result(result,token,revision)
        snapshot=service.read_pdf_page()
        assert service.open_pdf_result(result,snapshot['document']['token'],snapshot['revision'])
        assert str(result) in app.files and str(source) in app.files
        assert source.read_bytes()==source_bytes
    finally:
        service.close()
        for item in app.files.values():item['doc'].close()
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
