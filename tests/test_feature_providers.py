import json
import pymupdf

from document_workspace import Workspace
from plugin_library import load_provider


def test_extracted_translation_and_chat_use_host_document_and_transport(tmp_path, monkeypatch):
    source=tmp_path/'source.pdf'
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50,80),'Document information')
        doc.save(source)
    workspace=Workspace(source,settings_file=tmp_path/'settings.json')
    workspace.settings.update(ai_url='http://127.0.0.1:8000/v1',
                              translation_url='http://127.0.0.1:8095',ai_model='test')
    calls=[]
    def fake_http(method,url,body,headers,**kwargs):
        calls.append((method,url,body))
        return json.dumps({'id':'abc123'}).encode(),'application/json',{}
    def fake_json(method,url,body,**kwargs):
        calls.append((method,url,body))
        return {'choices':[{'message':{'content':'測試回答'}}]}
    monkeypatch.setattr('document_workspace._http',fake_http)
    monkeypatch.setattr('document_workspace._json',fake_json)
    try:
        assert workspace.start_translation('英文',mode='layout')['job']=='abc123'
        assert workspace.chat('摘要',scope='document')['answer']=='測試回答'
        assert calls[0][1].endswith('/jobs') and b'layout_mode' in calls[0][2]
        assert calls[1][1].endswith('/chat/completions')
        assert 'Document information' in calls[1][2]['messages'][1]['content']
        assert load_provider('ocr-provider','gateway').__file__.endswith('gateway.py')
    finally:workspace.close()


def test_extracted_signature_inventory_keeps_read_only_semantics(tmp_path):
    from pdf_signature_explorer import inspect_file
    source=tmp_path/'unsigned.pdf'
    with pymupdf.open() as doc:
        doc.new_page();doc.save(source)
    original=source.read_bytes();result=inspect_file(source)
    assert result['status']=='未簽署' and result['count']==0
    assert source.read_bytes()==original
