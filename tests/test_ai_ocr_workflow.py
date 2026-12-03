import io
import json

import pymupdf
from PIL import Image, ImageDraw, ImageFont

from document_workspace import Workspace
from pdf_editor_core import PdfEditSession


def test_ai_layout_is_saved_and_used_without_changing_pdf_appearance(tmp_path, monkeypatch):
    source = tmp_path / 'scan.pdf'
    image = Image.new('RGB', (1000, 240), 'white')
    ImageDraw.Draw(image).text((40, 55), '中文測試', fill='black',
                              font=ImageFont.truetype('C:/Windows/Fonts/msjh.ttc', 80))
    buf = io.BytesIO(); image.save(buf, format='PNG')
    with pymupdf.open() as doc:
        page = doc.new_page(width=500, height=120)
        page.insert_image(page.rect, stream=buf.getvalue())
        doc.save(source)
    layout = {'schema':'pdfqs-ocr-layout-v1', 'engine':'mineru', 'pages':[
        {'page_idx':0, 'regions':[{'bbox':[0,0,1,1], 'type':'text'}]}]}
    monkeypatch.setattr('ai_ocr_gateway.analyze', lambda *args: layout)
    w = Workspace(source, settings_file=tmp_path/'settings.json')
    try:
        result = w.ocr('chi_tra+eng', engine='mineru')
        assert result['engine'] == 'mineru' and result['layout_regions'] == 1
        with pymupdf.open(source) as before, pymupdf.open(w.current) as after:
            assert before[0].get_pixmap().samples == after[0].get_pixmap().samples
            assert json.loads(after.embfile_get('pdfqs_ocr_layout.json')) == layout
        session = PdfEditSession(str(w.current))
        try:
            assert any(x.get('ocr_region') == 0 for x in session.text_spans(0))
        finally:
            session.close()
    finally:
        w.close()
