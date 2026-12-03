import hashlib
import time
import tkinter as tk
from pathlib import Path

import pymupdf
from plugin_host import discover_plugins
from quick_sign import QuickSign


def test_signature_management_hash_and_existing_actions(tmp_path):
    source=tmp_path/'file.pdf'
    with pymupdf.open() as doc:doc.new_page();doc.save(source)
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        app.add_file(str(source));calls=[]
        app.open_signature_explorer=lambda:calls.append('inventory')
        app.inspect_audit_evidence=lambda:calls.append('audit')
        app.merge_parallel_signoffs=lambda:calls.append('parallel')
        specs,errors=discover_plugins(Path(__file__).resolve().parents[1]/'plugins')
        assert not errors
        app._open_plugin(next(x for x in specs if x.id=='signature-management'))
        tab=next(iter(app._plugin_tabs));state=app._plugin_tabs[tab];view=state['instance']
        view.path.set(str(source));view.expected.set(hashlib.sha256(source.read_bytes()).hexdigest());view.start()
        end=time.monotonic()+5
        while view.job and time.monotonic()<end:root.update();time.sleep(.02)
        assert view.job is None and '核對結果：相符' in view.output.get('1.0','end')
        for action in ('signature_inventory','audit_evidence','parallel_signoffs'):
            state['service'].invoke_tool(action)
        assert calls==['inventory','audit','parallel']
        assert app._close_plugin(tab)
    finally:
        for item in app.files.values():item['doc'].close()
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
