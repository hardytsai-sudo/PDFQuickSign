import io
import os
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont

from document_workspace import Workspace


def test_real_local_ocr_preserves_original_and_creates_text(tmp_path):
    tessdata = Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'Tesseract-OCR' / 'tessdata'
    if not (tessdata / 'eng.traineddata').is_file():
        pytest.skip('Tesseract English language data not installed')
    image = Image.new('RGB', (1200, 350), 'white')
    ImageDraw.Draw(image).text((50, 80), 'HELLO DOCUMENT 123', fill='black',
                               font=ImageFont.truetype('arial.ttf', 90))
    buf = io.BytesIO()
    image.save(buf, format='PNG')
    source = tmp_path / 'scanned.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=175)
        page.insert_image(page.rect, stream=buf.getvalue())
        doc.save(source)
    original = source.read_bytes()
    workspace = Workspace(source, settings_file=tmp_path / 'settings.json')
    try:
        result = workspace.ocr('eng')
        assert result['pages_recognized'] == 1
        with pymupdf.open(workspace.current) as doc:
            assert 'HELLO' in doc[0].get_text().upper()
        assert source.read_bytes() == original
    finally:
        workspace.close()


def test_bundled_chinese_english_ocr(tmp_path):
    from pdf_editor_advanced import bundled_tessdata
    assert bundled_tessdata()
    image = Image.new('RGB', (1300, 320), 'white')
    font = ImageFont.truetype('C:/Windows/Fonts/msjh.ttc', 88)
    ImageDraw.Draw(image).text((30, 80), '中文測試 HELLO 123', fill='black', font=font)
    buf = io.BytesIO(); image.save(buf, format='PNG')
    source = tmp_path / 'mixed.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page(width=650, height=160)
        page.insert_image(page.rect, stream=buf.getvalue())
        doc.save(source)
    original = source.read_bytes()
    workspace = Workspace(source, settings_file=tmp_path / 'settings.json')
    try:
        assert workspace.ocr('chi_tra+eng')['pages_recognized'] == 1
        with pymupdf.open(workspace.current) as doc:
            text = doc[0].get_text().replace(' ', '')
            assert '中文' in text and 'HELLO' in text.upper()
            with pymupdf.open(source) as original_doc:
                assert doc[0].get_pixmap().samples == original_doc[0].get_pixmap().samples
                assert doc[0].get_image_info()[0]['width'] == original_doc[0].get_image_info()[0]['width']
        assert source.read_bytes() == original
    finally:
        workspace.close()


def test_chinese_image_is_recognized_on_page_with_existing_english(tmp_path):
    image = Image.new('RGB', (1100, 250), 'white')
    font = ImageFont.truetype('C:/Windows/Fonts/msjh.ttc', 88)
    ImageDraw.Draw(image).text((30, 60), '中文測試', fill='black', font=font)
    buf = io.BytesIO(); image.save(buf, format='PNG')
    source = tmp_path / 'mixed_content.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page(width=550, height=240)
        page.insert_text((20, 35), 'EXISTING ENGLISH', fontsize=18)
        page.insert_image(pymupdf.Rect(0, 80, 550, 205), stream=buf.getvalue())
        doc.save(source)
    workspace = Workspace(source, settings_file=tmp_path / 'settings.json')
    try:
        assert workspace.ocr('chi_tra+eng')['pages_recognized'] == 1
        with pymupdf.open(workspace.current) as result, pymupdf.open(source) as original:
            text = result[0].get_text().replace(' ', '')
            assert '中文' in text and text.count('EXISTINGENGLISH') == 1
            assert result[0].get_pixmap().samples == original[0].get_pixmap().samples
    finally:
        workspace.close()


def test_chinese_vector_outlines_on_page_with_existing_english(tmp_path):
    # Build outlines as PDF vector rectangles, not an embedded image or font.
    mask = Image.new('1', (400, 80), 1)
    ImageDraw.Draw(mask).text((8, 4), '中文測試', fill=0,
                              font=ImageFont.truetype('C:/Windows/Fonts/msjh.ttc', 48))
    source = tmp_path / 'vector_chinese.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=160)
        page.insert_text((10, 20), 'ENGLISH', fontsize=14)
        shape = page.new_shape()
        for y in range(mask.height):
            x = 0
            while x < mask.width:
                if mask.getpixel((x, y)):
                    x += 1
                    continue
                start = x
                while x < mask.width and not mask.getpixel((x, y)):
                    x += 1
                shape.draw_rect(pymupdf.Rect(start, y + 50, x, y + 51))
        shape.finish(fill=(0, 0, 0), color=None)
        shape.commit()
        assert not page.get_image_info() and page.get_drawings()
        doc.save(source)
    workspace = Workspace(source, settings_file=tmp_path / 'settings.json')
    try:
        assert workspace.ocr('chi_tra+eng')['pages_recognized'] == 1
        with pymupdf.open(workspace.current) as result, pymupdf.open(source) as original:
            text = result[0].get_text().replace(' ', '')
            assert '中文' in text and text.count('ENGLISH') == 1
            assert result[0].get_pixmap().samples == original[0].get_pixmap().samples
    finally:
        workspace.close()
