import time
import tkinter as tk
from pathlib import Path

import pymupdf
from plugin_host import discover_plugins
from quick_sign import QuickSign


def test_compare_plugin_runs_in_main_workspace(tmp_path):
    first=tmp_path/'first.pdf';second=tmp_path/'second.pdf'
    for path,text in ((first,'one'),(second,'two')):
        with pymupdf.open() as doc:
            doc.new_page().insert_text((40,70),text);doc.save(path)
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        assert app.add_file(str(first))
        specs,errors=discover_plugins(Path(__file__).resolve().parents[1]/'plugins')
        assert not errors
        app._open_plugin(next(x for x in specs if x.id=='document-compare'))
        tab=next(iter(app._plugin_tabs));state=app._plugin_tabs[tab];instance=state['instance']
        instance.left.set(str(first));instance.right.set(str(second));instance.start()
        deadline=time.monotonic()+10
        while instance.job and time.monotonic()<deadline:
            root.update();time.sleep(.02)
        assert instance.job is None
        assert '-one' in instance.output.get('1.0','end') and '+two' in instance.output.get('1.0','end')
        assert app._close_plugin(tab)
    finally:
        for item in app.files.values():item['doc'].close()
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
