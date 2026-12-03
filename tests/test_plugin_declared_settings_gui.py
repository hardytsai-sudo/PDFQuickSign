import json
import tkinter as tk

from plugin_host import discover_plugins
from plugin_services import PluginServices
from quick_sign import QuickSign


def test_declared_category_places_settings_in_existing_page_and_preserves_draft(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    folder = tmp_path / 'plugins' / 'demo'; folder.mkdir(parents=True)
    (folder / 'plugin.py').write_text('raise RuntimeError("must not import")', encoding='utf-8')
    manifest = {'id':'demo', 'name':'Demo', 'version':'1', 'api_version':1, 'entry':'plugin.py',
                'settings_category':'ai', 'requires_capabilities':['settings.categories','settings.field_categories'],
                'settings':[{'key':'model', 'label':'模型', 'type':'text', 'default':'first'},
                            {'key':'quality', 'label':'品質', 'type':'text', 'default':'normal', 'category':'output'}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: folder.parent)
        app._select_settings_group('連線與整合')
        assert app._plugin_category_panels['ai'].winfo_children()
        assert app._plugin_category_panels['output'].winfo_children()
        assert not app._plugin_category_panels['date'].winfo_children()
        app._plugin_setting_forms['demo']['model'].set('draft')
        app._plugin_setting_forms['demo']['quality'].set('high')
        app._select_settings_group('外掛')
        assert app._plugin_setting_forms['demo']['model'].get() == 'draft'
        assert app._plugin_setting_forms['demo']['quality'].get() == 'high'
        assert app._save_plugin_settings_draft('demo')
        assert PluginServices(app, 'demo').read_settings() == {'model':'draft','quality':'high'}
        assert discover_plugins(folder.parent)[0][0].settings_category == 'ai'
        manifest['settings'][1]['category'] = 'unknown'
        (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
        assert 'unsupported setting field category' in discover_plugins(folder.parent)[1][0]
        manifest['settings'][1]['category'] = 'output'
        manifest['settings_category'] = 'unknown'
        (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
        assert 'unsupported settings category' in discover_plugins(folder.parent)[1][0]
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_settings_are_displayed_saved_and_preserve_other_keys(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugin_root=tmp_path/'plugins';plugin_root.mkdir()
    folder=plugin_root/'demo';folder.mkdir()
    marker=tmp_path/'executed'
    (folder/'plugin.py').write_text(f'from pathlib import Path\nPath({str(marker)!r}).touch()\n',encoding='utf-8')
    manifest={'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
       'settings':[{'key':'enabled','label':'啟用','type':'boolean','default':False},
                   {'key':'quality','label':'品質','type':'choice','options':['普通','高'],'default':'普通'},
                   {'key':'count','label':'數量','type':'integer','min':1,'max':5,'default':1},
                   {'key':'name','label':'名稱','type':'text','default':''}]}
    path=folder/'plugin.json';path.write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:plugin_root)
        service=PluginServices(app,'demo')
        service.write_settings({'unrelated':'keep','count':2})
        service.close()
        app._select_settings_group('外掛')
        assert not marker.exists()
        fields=app._plugin_setting_forms['demo']
        assert fields['count'].get()=='2'
        fields['enabled'].set(True);fields['quality'].set('高');fields['count'].set('4');fields['name'].set('測試')
        app._refresh_plugin_settings()
        assert app._plugin_setting_forms['demo']['name'].get()=='測試'
        monkeypatch.setattr('quick_sign.messagebox.askyesnocancel',lambda *a,**k:None)
        app.close()
        assert root.winfo_exists() and 'demo' in app._plugin_settings_drafts
        assert app._save_plugin_settings_draft('demo')
        saved=PluginServices(app,'demo').read_settings()
        assert saved=={'unrelated':'keep','count':4,'enabled':True,'quality':'高','name':'測試'}
        app._plugin_setting_forms['demo']['count'].set('3')
        PluginServices(app,'demo').update_settings({'quality':'普通','unrelated':'updated'})
        errors=[];monkeypatch.setattr('quick_sign.messagebox.showerror',lambda *a,**k:errors.append(a))
        assert not app._save_plugin_settings_draft('demo') and errors
        assert PluginServices(app,'demo').read_settings()['count']==4
        monkeypatch.setattr('quick_sign.messagebox.askyesno',lambda *a,**k:True)
        app._discard_plugin_settings_draft('demo')
        assert app._plugin_setting_forms['demo']['quality'].get()=='普通'
        app._plugin_setting_forms['demo']['count'].set('3')
        assert app._save_plugin_settings_draft('demo')
        saved=PluginServices(app,'demo').read_settings()
        assert saved['unrelated']=='updated' and saved['count']==3
        app._plugin_setting_forms['demo']['count'].set('99')
        errors.clear()
        assert not app._save_plugin_settings_draft('demo') and errors
        assert PluginServices(app,'demo').read_settings()==saved
        app._plugin_setting_forms['demo']['count'].set('3')
        manifest['settings'][0]['label']='已變更'
        path.write_text(json.dumps(manifest),encoding='utf-8')
        assert not app._save_plugin_settings_draft('demo')
        assert PluginServices(app,'demo').read_settings()==saved
        manifest['settings'][0]['default']='invalid'
        path.write_text(json.dumps(manifest),encoding='utf-8')
        assert discover_plugins(plugin_root)[1]
    finally:
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
