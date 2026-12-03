import importlib.util
import io
import threading
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont


def module(plugin_id):
    path=Path(__file__).resolve().parents[1]/'plugins'/plugin_id/'service.py'
    spec=importlib.util.spec_from_file_location('test_'+plugin_id.replace('-','_'),path)
    loaded=importlib.util.module_from_spec(spec);spec.loader.exec_module(loaded);return loaded


def test_compare_reports_changes_and_image_only_page(tmp_path):
    first=tmp_path/'a.pdf';second=tmp_path/'b.pdf'
    for path,text in ((first,'Hello one'),(second,'Hello two')):
        with pymupdf.open() as doc:
            doc.new_page().insert_text((40,70),text);doc.new_page();doc.save(path)
    output=module('document-compare').compare(first,second,threading.Event())
    assert '-Hello one' in output and '+Hello two' in output and '掃描頁請先 OCR' in output
    cancelled=threading.Event();cancelled.set()
    assert module('document-compare').compare(first,second,cancelled) is None


def test_batch_local_ocr_preserves_original_and_never_overwrites(tmp_path):
    image=Image.new('RGB',(1200,300),'white')
    ImageDraw.Draw(image).text((30,60),'HELLO TEST',fill='black',font=ImageFont.truetype('arial.ttf',85))
    data=io.BytesIO();image.save(data,format='PNG')
    source=tmp_path/'sample.pdf'
    with pymupdf.open() as doc:
        page=doc.new_page(width=600,height=150);page.insert_image(page.rect,stream=data.getvalue());doc.save(source)
    original=source.read_bytes();existing=tmp_path/'sample_OCR.pdf';existing.write_bytes(b'keep')
    records=module('batch-tools').run_ocr([source,tmp_path/'missing.pdf'],tmp_path,threading.Event())
    output=tmp_path/'sample_OCR_2.pdf'
    assert output.is_file() and source.read_bytes()==original and existing.read_bytes()==b'keep'
    with pymupdf.open(output) as doc:assert 'HELLO' in doc[0].get_text().upper()
    assert records[0][1].startswith('完成') and records[1][1].startswith('失敗')
