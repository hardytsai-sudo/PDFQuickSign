import json
import os
import tkinter as tk
from tkinter import ttk
import uuid

import pytest

from plugin_services import PluginServices
from quick_sign import QuickSign


@pytest.mark.skipif(os.name != 'nt', reason='Windows Credential Manager required')
def test_secret_entry_is_masked_and_not_saved_as_json(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
    plugin_id='gui'+uuid.uuid4().hex
    plugin_root=tmp_path/'plugins';plugin_root.mkdir();folder=plugin_root/'demo';folder.mkdir()
    marker=tmp_path/'executed'
    manifest={'id':plugin_id,'name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
              'settings':[{'key':'api-token','label':'API 機密','type':'secret'},
                          {'key':'enabled','label':'啟用','type':'boolean','default':False}]}
    (folder/'plugin.json').write_text(json.dumps(manifest),encoding='utf-8')
    (folder/'plugin.py').write_text(f'from pathlib import Path\nPath({str(marker)!r}).touch()\n',encoding='utf-8')
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    service=PluginServices(app,plugin_id)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:plugin_root)
        app._refresh_plugin_settings()
        assert not marker.exists()
        entry=app._plugin_secret_entries[(plugin_id,'api-token')]
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)
        secret_widgets=[widget for widget in descendants(app._plugin_settings_list)
            if isinstance(widget,ttk.Entry) and str(widget.cget('textvariable'))==str(entry)]
        assert len(secret_widgets)==1 and secret_widgets[0].cget('show')
        entry.set('temporary-secret-value')
        app._refresh_plugin_settings()
        assert app._plugin_secret_entries[(plugin_id,'api-token')].get()=='temporary-secret-value'
        monkeypatch.setattr('quick_sign.messagebox.askyesno',lambda *a,**k:False)
        app.close();assert root.winfo_exists()
        assert app._save_plugin_secret(plugin_id,'api-token')
        assert entry.get()=='' and service.get_secret('api-token')=='temporary-secret-value'
        app._plugin_setting_forms[plugin_id]['enabled'].set(True)
        assert app._save_plugin_settings_draft(plugin_id)
        assert service.read_settings()=={'enabled':True}
        assert 'temporary-secret-value' not in service.settings_path().read_text(encoding='utf-8')
        assert app._plugin_secret_status[(plugin_id,'api-token')].get()=='已設定（不回顯）'
        monkeypatch.setattr('quick_sign.messagebox.askyesno',lambda *a,**k:True)
        assert app._delete_plugin_secret(plugin_id,'api-token') and service.get_secret('api-token') is None
        manifest['settings'][0]['default']='not-allowed'
        (folder/'plugin.json').write_text(json.dumps(manifest),encoding='utf-8')
        from plugin_host import discover_plugins
        assert discover_plugins(plugin_root)[1]
    finally:
        service.delete_secret('api-token');service.close()
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
