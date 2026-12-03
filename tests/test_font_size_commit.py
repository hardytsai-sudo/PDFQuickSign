from types import SimpleNamespace
import os
import tkinter as tk

import pymupdf

from pdf_editor_gui import PdfEditorWindow


def test_font_size_commit_applies_only_when_selected_size_changes():
    calls = []
    editor = SimpleNamespace(_inline=None, font_size=SimpleNamespace(get=lambda: 18),
        _selected=lambda: [{'kind':'text','fontsize':12}],
        apply_selected_format=lambda **kw: calls.append(kw))
    PdfEditorWindow._commit_font_size(editor)
    assert calls == [{'use_font_size': True}]
    editor._selected = lambda: [{'kind':'text','fontsize':18}]
    PdfEditorWindow._commit_font_size(editor)
    assert len(calls) == 1


def test_selected_pdf_text_font_size_changes_in_document(tmp_path):
    source=tmp_path/'font.pdf'
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50,80),'EXAMPLE',fontsize=12)
        doc.save(source)
    root=tk.Tk()
    root.withdraw()
    editor=PdfEditorWindow(root,os.fspath(source))
    try:
        editor.render()
        index=next(i for i,obj in enumerate(editor._objects) if obj.get('text')=='EXAMPLE')
        editor.selected=[index]
        editor.font_size.set(18)
        editor._commit_font_size()
        spans=editor.session.doc[0].get_text('dict')['blocks'][0]['lines'][0]['spans']
        assert spans[0]['text']=='EXAMPLE'
        assert abs(spans[0]['size']-18)<.1
    finally:
        editor.session.close()
        editor.win.destroy()
        root.destroy()
