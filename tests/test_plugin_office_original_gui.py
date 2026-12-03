import hashlib
import os
import tkinter as tk
import zipfile

import pytest

from plugin_services import PluginServices
from quick_sign import QuickSign


def make_package(path, content):
    with zipfile.ZipFile(path, 'w') as package:
        package.writestr('[Content_Types].xml', '<Types/>')
        package.writestr('_rels/.rels', '<Relationships/>')
        package.writestr(content, 'payload1')


def test_office_disk_bytes_switches_and_hash_recheck(tmp_path, monkeypatch):
    paths=[tmp_path/'one.docx',tmp_path/'two.xlsx',tmp_path/'three.pptx']
    for path,content in zip(paths,['word/document.xml','xl/workbook.xml','ppt/presentation.xml']):
        make_package(path,content)
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    service=PluginServices(app,'office-test')
    try:
        monkeypatch.setattr(app,'_document_signature_status',lambda path:'unknown')
        for path in paths:
            assert app.add_office_file(str(path));app.on_tab()
            result=service.read_original_office()
            assert result['office_bytes']==path.read_bytes() and result['disk_only'] is True
            assert result['sha256']==hashlib.sha256(path.read_bytes()).hexdigest()
        app.tabs.select(app.office_files[str(paths[0])]['tab']);app.on_tab()
        first=service.read_original_office()
        app.tabs.select(app.office_files[str(paths[1])]['tab'])
        assert app._plugin_last_document==str(paths[0])
        with pytest.raises(RuntimeError,match='選取的文件已變更'):
            service.read_original_office(expected_document_token=first['document']['token'])
        app.tabs.select(app.office_files[str(paths[0])]['tab']);app.on_tab()
        before=paths[0].stat();raw=paths[0].read_bytes();changed=raw.replace(b'payload1',b'payload2')
        assert changed!=raw and len(changed)==len(raw)
        paths[0].write_bytes(changed);os.utime(paths[0],ns=(before.st_atime_ns,before.st_mtime_ns))
        with pytest.raises(RuntimeError,match='雜湊已變更'):
            service.read_original_office(expected_document_token=first['document']['token'],expected_sha256=first['sha256'])
        paths[0].write_bytes(raw)
        broken=tmp_path/'broken.docx'
        with zipfile.ZipFile(broken,'w') as package:package.writestr('[Content_Types].xml','<Types/>')
        assert app.add_office_file(str(broken));app.on_tab()
        with pytest.raises(ValueError,match='缺少必要項目'):service.read_original_office()
    finally:
        service.close();root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
