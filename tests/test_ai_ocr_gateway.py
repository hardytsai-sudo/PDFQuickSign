import io
import json
import zipfile

import pymupdf
import pytest

from ai_ocr_gateway import _regions, analyze
from document_workspace import IntegrationError


def test_regions_require_matching_pages_and_normalized_boxes():
    page = {'page_idx':0,'blocks':[{'type':'text','bbox':[.1,.2,.4,.3]}]}
    result = _regions([page], 1, 'mineru')
    assert result['pages'][0]['regions'][0]['bbox'] == [.1,.2,.4,.3]
    with pytest.raises(IntegrationError): _regions([page], 2, 'mineru')
    with pytest.raises(IntegrationError): _regions([{'blocks':[{'bbox':[0,0,42,5]}]}], 1, 'mineru')


def test_mineru_multipart_accepts_gateway_zip(tmp_path, monkeypatch):
    source = tmp_path / 'input.pdf'
    with pymupdf.open() as doc:
        doc.new_page(); doc.save(source)
    payload = {'pages':[{'page_idx':0,'blocks':[{'type':'text','bbox':[.1,.1,.9,.2]}]}]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as archive:
        archive.writestr('structured_content.json', json.dumps(payload))
    calls = []
    def fake_http(method, url, body, headers, **kwargs):
        calls.append((method, url, body, headers))
        return buf.getvalue(), 'application/zip', {}
    monkeypatch.setattr('document_workspace._http', fake_http)
    result = analyze(source, 'http://192.168.12.63:8000/v1', 'mineru')
    assert calls[0][1].endswith('/v1/document/parse')
    assert b'name="file"' in calls[0][2]
    assert result['engine'] == 'mineru' and result['pages'][0]['regions']


def test_paddle_layout_response_is_normalized(tmp_path, monkeypatch):
    source = tmp_path / 'input.pdf'
    with pymupdf.open() as doc:
        doc.new_page(); doc.save(source)
    result = {'result':{'layoutParsingResults':[{'prunedResult':{'width':100,'height':200,
        'parsing_res_list':[{'block_bbox':[10,20,90,60],'block_label':'text'}]}}]}}
    def fake_http(method, url, body, headers, **kwargs):
        assert url.endswith('/paddleocr/v1/layout-parsing')
        assert json.loads(body)['fileType'] == 0
        return json.dumps(result).encode(), 'application/json', {}
    monkeypatch.setattr('document_workspace._http', fake_http)
    layout = analyze(source, 'http://192.168.12.63:8000/v1', 'paddle')
    assert layout['pages'][0]['regions'][0]['bbox'] == [.1,.1,.9,.3]


def test_paddle_unavailable_does_not_silently_switch_to_local(tmp_path, monkeypatch):
    source = tmp_path / 'input.pdf'
    with pymupdf.open() as doc:
        doc.new_page(); doc.save(source)
    def unavailable(*args, **kwargs):
        raise IntegrationError('服務回覆 HTTP 404：PaddleOCR 路由不存在')
    monkeypatch.setattr('document_workspace._http', unavailable)
    with pytest.raises(IntegrationError, match='404'):
        analyze(source, 'http://192.168.12.63:8000/v1', 'paddle')
