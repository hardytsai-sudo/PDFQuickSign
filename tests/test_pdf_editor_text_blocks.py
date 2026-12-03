from pathlib import Path

import pymupdf
import pytest

from pdf_editor_core import PdfEditSession
from pdf_editor_advanced import AdvancedPdfTools


def test_invisible_ocr_characters_group_without_editing_background(tmp_path):
    source = tmp_path / 'ocr.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=200)
        for i, char in enumerate('中文測試'):
            page.insert_text((40 + i * 12, 70), char, fontname='china-t', fontsize=12, render_mode=3)
        doc.save(source)
    session = PdfEditSession(str(source))
    try:
        entries = [item for item in session.text_spans(0) if item.get('ocr_text')]
        assert len(entries) == 1 and entries[0]['text'] == '中文測試'
        with pytest.raises(ValueError, match='OCR'):
            session.replace_span(0, entries[0], '改寫')
        assert '中文測試' in session.doc[0].get_text().replace(' ', '')
    finally:
        session.close()


def test_vector_ocr_can_edit_delete_and_undo_without_removing_table(tmp_path):
    source = tmp_path / 'outlined.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page(width=200, height=120)
        page.draw_line((10, 75), (190, 75), color=(0, 0, 0), width=1)
        for i, char in enumerate('中文'):
            page.draw_rect(pymupdf.Rect(40 + i * 12, 58, 50 + i * 12, 69), color=None, fill=(0, 0, 0))
            page.insert_text((40 + i * 12, 70), char, fontname='china-t', fontsize=12, render_mode=3)
        doc.save(source)
    session = PdfEditSession(str(source))
    try:
        item = next(x for x in session.editable_objects(0) if x.get('ocr_text'))
        assert item['text'] == '中文'
        before = session.doc[0].get_pixmap().samples
        session.replace_span(0, item, '測試', fontsize=item['fontsize'])
        assert '測試' in session.doc[0].get_text()
        assert any(abs(d['rect'].y0-75) < 1 for d in session.doc[0].get_drawings())
        assert session.undo()
        assert session.doc[0].get_pixmap().samples == before
        item = next(x for x in session.editable_objects(0) if x.get('ocr_text'))
        assert session.delete_objects(0, [item])
        assert '中文' not in session.doc[0].get_text().replace(' ', '')
        assert any(abs(d['rect'].y0-75) < 1 for d in session.doc[0].get_drawings())
        assert session.undo()
        assert session.doc[0].get_pixmap().samples == before
    finally:
        session.close()


def _save_source(path: Path, draw):
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    draw(page)
    doc.save(path)
    doc.close()


def test_same_line_words_are_independent_editable_objects(tmp_path):
    source = tmp_path / 'styled-line.pdf'

    def draw(page):
        page.insert_text((50, 80), 'Hello ', fontsize=12)
        page.insert_text((82, 80), 'world', fontsize=12, color=(1, 0, 0))
        page.insert_text((50, 110), 'Keep this text', fontsize=12)

    _save_source(source, draw)
    session = PdfEditSession(source)
    try:
        words = session.text_spans(0)
        assert [item['text'] for item in words] == [
            'Hello', 'world', 'Keep', 'this', 'text']

        session.replace_span(0, words[0], 'Hi')
        extracted = session.doc[0].get_text()
        assert 'Hi' in extracted
        assert 'world' in extracted
        assert 'Keep this text' in extracted
    finally:
        session.close()


def test_inline_edit_joins_same_style_run_with_spaces_without_erasing_next_line(tmp_path):
    source = tmp_path / 'inline-run.pdf'
    _save_source(source, lambda page: (page.insert_text((50,80), 'Hello wonderful world', fontsize=12),
                                       page.insert_text((50,110), 'Keep other line', fontsize=12)))
    session = PdfEditSession(source)
    try:
        word = next(item for item in session.text_spans(0) if item['text'] == 'wonderful')
        run = session.inline_text_run(0, word)
        assert run['text'] == 'Hello wonderful world'
        session.replace_span(0, run, 'Hello PDF world')
        result = session.doc[0].get_text()
        assert 'Hello PDF world' in result and 'Keep other line' in result
        assert 'wonderful' not in result
    finally:
        session.close()


def test_wrapped_textbox_exposes_each_word_not_a_large_paragraph(tmp_path):
    source = tmp_path / 'paragraph.pdf'

    def draw(page):
        page.insert_textbox(pymupdf.Rect(50, 50, 180, 120),
                            'First line\nSecond line', fontsize=12)

    _save_source(source, draw)
    session = PdfEditSession(source)
    try:
        words = session.text_spans(0)
        assert [item['text'] for item in words] == ['First','line','Second','line']
        assert all(item['line_no'] in (0,1) for item in words)
    finally:
        session.close()


def test_chinese_text_is_grouped_as_a_phrase_not_one_character_at_a_time(tmp_path):
    source = tmp_path / 'chinese.pdf'

    def draw(page):
        page.insert_text((50,80),'快速簽署',fontname='china-t',fontsize=12)

    _save_source(source,draw)
    session=PdfEditSession(source)
    try:
        chars=session.text_spans(0)
        assert [item['text'] for item in chars] == ['快速簽署']
        session.reformat_spans(0,chars,fontsize=18,color='#CC0000')
        extracted=session.doc[0].get_text()
        assert all(char in extracted for char in '快速簽署')
    finally:
        session.close()


def test_rotated_page_text_uses_display_coordinates_and_remains_editable(tmp_path):
    source=tmp_path/'rotated.pdf'
    doc=pymupdf.open()
    page=doc.new_page(width=400,height=300)
    page.insert_text((50,80),'ROTATED',fontsize=12)
    page.set_rotation(90)
    doc.save(source)
    doc.close()

    session=PdfEditSession(source)
    try:
        words=session.text_spans(0)
        assert [item['text'] for item in words]==['ROTATED']
        rect=pymupdf.Rect(words[0]['rect'])
        assert session.doc[0].rect.contains(rect)
        assert tuple(rect)!=tuple(words[0]['source_rect'])
        session.replace_span(0,words[0],'EDITED')
        assert 'EDITED' in session.doc[0].get_text()
    finally:
        session.close()


def test_text_form_value_is_exposed_and_directly_updatable(tmp_path):
    source=tmp_path/'form.pdf'
    doc=pymupdf.open()
    page=doc.new_page(width=400,height=300)
    widget=pymupdf.Widget()
    widget.field_name='employee'
    widget.field_type=pymupdf.PDF_WIDGET_TYPE_TEXT
    widget.field_value='Original'
    widget.rect=pymupdf.Rect(50,60,220,90)
    page.add_widget(widget)
    doc.save(source)
    doc.close()

    session=PdfEditSession(source)
    try:
        fields=[item for item in session.editable_objects(0) if item['kind']=='form']
        assert len(fields)==1
        assert fields[0]['text']=='Original'
        AdvancedPdfTools(session).update_form_widget(0,fields[0]['xref'],'Changed')
        assert next(session.doc[0].widgets()).field_value=='Changed'
    finally:
        session.close()
