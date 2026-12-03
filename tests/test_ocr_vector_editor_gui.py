import tkinter as tk
import pymupdf

from pdf_editor_gui import PdfEditorWindow


def test_ocr_vector_inline_edit_and_delete(tmp_path):
    source = tmp_path / 'outlined.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page(width=300, height=160)
        for i, char in enumerate('中文'):
            page.draw_rect(pymupdf.Rect(40 + i*12, 58, 50 + i*12, 69), color=None, fill=(0, 0, 0))
            page.insert_text((40 + i*12, 70), char, fontname='china-t', fontsize=12, render_mode=3)
        doc.save(source)
    root = tk.Tk(); root.withdraw()
    editor = PdfEditorWindow(root, str(source))
    try:
        editor.render()
        item = next(x for x in editor._objects if x.get('ocr_text'))
        assert all(abs(a-b) < .2 for a,b in zip(item['rect'], (40, 58, 62, 69)))
        assert abs(item['fontsize']-11.66) < .2
        editor._start_inline(item)
        assert editor._inline is not None
        assert editor._inline['width'] <= 24 and editor._inline['height'] <= 12
        edit = editor._inline['edit']
        edit.delete(0, 'end'); edit.insert(0, '測試')
        editor._apply_inline()
        assert '測試' in editor.session.doc[0].get_text()
        assert editor.session.undo()
        editor.render()
        index = next(i for i,x in enumerate(editor._objects) if x.get('ocr_text'))
        editor.selected = [index]
        editor.delete_selection()
        assert '中文' not in editor.session.doc[0].get_text().replace(' ', '')
    finally:
        editor.session.close(); editor.win.destroy(); root.destroy()
