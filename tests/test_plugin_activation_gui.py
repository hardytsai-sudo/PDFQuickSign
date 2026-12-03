import json
import tkinter as tk

from plugin_host import CORE_PROVIDERS, disabled_plugins, discover_plugins, set_plugin_enabled
from quick_sign import QuickSign


def test_activation_blocks_entry_and_preserves_plugin_files(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
    root_dir=tmp_path/'plugins';root_dir.mkdir();folder=root_dir/'demo';folder.mkdir()
    marker=tmp_path/'executed'
    manifest={'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
              'commands':[{'id':'run','label':'Run','group':'document','surfaces':['toolbar']}]}
    (folder/'plugin.json').write_text(json.dumps(manifest),encoding='utf-8')
    (folder/'plugin.py').write_text(
        f'from pathlib import Path\nclass P:\n def run_command(self,v): Path({str(marker)!r}).touch()\n'
        'def create_plugin(host,parent): return P()\n',encoding='utf-8')
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:root_dir)
        warnings=[];monkeypatch.setattr('quick_sign.messagebox.showwarning',lambda *a,**k:warnings.append(a))
        app._refresh_plugin_settings()
        assert len(app._declared_toolbar_buttons)==1
        assert app._set_plugin_enabled('demo') and 'demo' in disabled_plugins()
        assert not app._declared_toolbar_buttons and folder.exists()
        spec=discover_plugins(root_dir)[0][0]
        app._open_plugin(spec);app._invoke_plugin_command('demo','run')
        assert warnings and not marker.exists() and not app._plugin_tabs
        assert app._set_plugin_enabled('demo') and 'demo' not in disabled_plugins()
        assert len(app._declared_toolbar_buttons)==1
        app._plugin_settings_drafts['demo']={'pending':True}
        assert not app._set_plugin_enabled('demo')
        del app._plugin_settings_drafts['demo']
        app._open_plugin(spec)
        assert app._plugin_tabs and not app._set_plugin_enabled('demo')
        tab=next(iter(app._plugin_tabs));assert app._close_plugin(tab)
        assert app._set_plugin_enabled('demo')
        assert 'demo' in disabled_plugins()
        assert not CORE_PROVIDERS
    finally:
        for tab in list(app._plugin_tabs):app._close_plugin(tab,check=False)
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()


def test_corrupt_activation_state_fails_closed_without_crashing(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
    root_dir=tmp_path/'plugins';root_dir.mkdir();folder=root_dir/'demo';folder.mkdir()
    manifest={'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py'}
    (folder/'plugin.json').write_text(json.dumps(manifest),encoding='utf-8')
    (folder/'plugin.py').write_text('def create_plugin(host,parent): return object()\n',encoding='utf-8')
    control=tmp_path/'local'/'PDFQuickSign'/'plugin_settings'/'__host_plugin_control.json'
    control.parent.mkdir(parents=True);control.write_text('{invalid',encoding='utf-8')
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:root_dir)
        warnings=[];monkeypatch.setattr('quick_sign.messagebox.showwarning',lambda *a,**k:warnings.append(a))
        app._refresh_plugin_settings()
        app._open_plugin(discover_plugins(root_dir)[0][0])
        assert warnings and not app._plugin_tabs
        labels=[str(child.cget('text')) for child in app._plugin_settings_list.winfo_children()
                if child.winfo_class() in ('TLabel','Label')]
        assert any('無法讀取' in label for label in labels)
        assert control.read_text(encoding='utf-8')=='{invalid'
    finally:
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
