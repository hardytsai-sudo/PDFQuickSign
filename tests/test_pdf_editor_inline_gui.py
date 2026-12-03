import os
import tkinter as tk

import pymupdf

from pdf_editor_gui import PdfEditorWindow


def test_small_existing_text_uses_canvas_caret_without_visible_entry(tmp_path):
    source=tmp_path/'small-text.pdf'
    doc=pymupdf.open()
    page=doc.new_page(width=400,height=300)
    page.insert_text((50,80),'tiny text',fontsize=8)
    doc.save(source)
    doc.close()

    root=tk.Tk()
    root.withdraw()
    editor=None
    try:
        editor=PdfEditorWindow(root,os.fspath(source))
        editor.win.update_idletasks()
        editor.render()
        item=next(value for value in editor._objects
                  if value.get('kind')=='text' and value.get('text')=='tiny')
        editor._start_inline(item)
        root.update_idletasks()

        assert editor._inline is not None
        assert editor._inline['existing'] is True
        canvas_types=[editor.canvas.type(item_id)
                      for item_id in editor.canvas.find_withtag('editor-inline')]
        assert 'window' not in canvas_types
        assert 'text' in canvas_types
        assert 'line' in canvas_types
        assert editor._inline['edit'].winfo_x()<0
    finally:
        if editor is not None:
            editor._cancel_inline()
            editor.session.close()
            editor.win.destroy()
        root.destroy()
