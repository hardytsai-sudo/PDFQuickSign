from pathlib import Path
import json
import tkinter as tk

from plugin_host import discover_plugins
from quick_sign import QuickSign


def test_feature_plugin_registers_and_removes_toolbar_command(tmp_path):
    root=tk.Tk();root.withdraw()
    app=QuickSign(root,dnd_available=False)
    try:
        calls=[]
        app.open_document_tool=lambda name:calls.append(name) or True
        specs,errors=discover_plugins(Path(__file__).resolve().parents[1]/'plugins')
        assert not errors
        before=tuple(app.tabs.tabs())
        app._open_plugin(next(x for x in specs if x.id=='ocr-provider'))
        assert calls==['ocr'] and tuple(app.tabs.tabs())==before and not app._plugin_tabs
        folder=tmp_path/'test';folder.mkdir()
        (folder/'plugin.json').write_text(json.dumps({'id':'test-tool','name':'Test','version':'1','api_version':1,'entry':'plugin.py'}),encoding='utf-8')
        (folder/'plugin.py').write_text("from tkinter import ttk\nclass P:\n def __init__(self,host):\n  self.remove=host.register_command('Test',lambda:host.invoke_tool('ocr'))\n  self.remove_settings=host.register_settings('Test',lambda frame:ttk.Label(frame,text='設定').pack())\n def close(self): self.remove(); self.remove_settings()\ndef create_plugin(host,parent): return P(host)\n",encoding='utf-8')
        sample,_=discover_plugins(tmp_path)
        app._open_plugin(sample[0])
        root.update_idletasks()
        tab=next(iter(app._plugin_tabs));state=app._plugin_tabs[tab]
        service=state['service'];assert len(service._commands)==1
        assert len(service._setting_panels)==1
        app.show_settings('外掛')
        assert app.settings_group.get()=='外掛'
        button=service._commands[0];button.invoke()
        assert calls==['ocr','ocr']
        assert app._close_plugin(tab) and not button.winfo_exists() and service.closed and not service._setting_panels
    finally:
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
