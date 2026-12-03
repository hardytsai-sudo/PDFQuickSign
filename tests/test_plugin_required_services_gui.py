import json
import tkinter as tk

from plugin_host import discover_plugins
from plugin_services import PluginServices
from quick_sign import QuickSign


def test_command_waits_for_expected_service_provider_and_updates_toolbar(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'; marker = tmp_path / 'executed'
    manifests = {
        'provider': {'id':'provider','name':'Provider','version':'1','api_version':1,'entry':'plugin.py'},
        'consumer': {'id':'consumer','name':'Consumer','version':'1','api_version':1,'entry':'plugin.py',
            'commands':[{'id':'run','label':'執行流程','group':'document','surfaces':['menu','toolbar'],
                'requires_services':[{'name':'example.workflow_v1','provider':'provider'}]}]}}
    codes = {
        'provider': 'class P:\n def __init__(self,host): host.register_service("example.workflow_v1",lambda op,data:{"ok":True})\ndef create_plugin(host,parent): return P(host)\n',
        'consumer': f'from pathlib import Path\nclass P:\n def run_command(self,cmd): Path({str(marker)!r}).touch()\ndef create_plugin(host,parent): return P()\n'}
    for name, manifest in manifests.items():
        folder = plugins / name; folder.mkdir(parents=True)
        (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
        (folder / 'plugin.py').write_text(codes[name], encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        app._refresh_plugin_settings()
        button = app._declared_toolbar_buttons[0]
        assert str(button.cget('state')) == 'disabled' and not marker.exists()
        labels = [str(w.cget('text')) for w in app._plugin_cards['consumer'][1].winfo_children()
                  if w.winfo_class() in ('TLabel','Label')]
        assert any('等待服務' in label and 'provider' in label for label in labels)
        controls = [w for w in app._plugin_cards['consumer'][1].winfo_children() if w.winfo_class() == 'TButton']
        assert any('開啟提供者：Provider' == str(w.cget('text')) for w in controls)
        other = PluginServices(app, 'other')
        remove = other.register_service('example.workflow_v1', lambda op, data: {})
        root.update_idletasks()
        assert str(button.cget('state')) == 'disabled'
        remove(); other.close()
        menu = tk.Menu(root, tearoff=False); app._populate_plugin_commands(menu, 'document')
        assert menu.entrycget(0, 'state') == 'disabled'
        assert '開啟服務提供者：Provider' == menu.entrycget(1, 'label')
        assert menu.entrycget(1, 'state') == 'normal'
        menu.invoke(1); root.update_idletasks()
        assert str(button.cget('state')) == 'normal'
        button.invoke(); assert marker.exists()
        tab = next(tab for tab, state in app._plugin_tabs.items() if state['id'] == 'provider')
        assert app._close_plugin(tab); root.update_idletasks()
        assert str(button.cget('state')) == 'disabled'
        menu.destroy()
    finally:
        for tab in list(app._plugin_tabs): app._close_plugin(tab, check=False)
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_provider_display_explains_missing_disabled_and_dependency(tmp_path):
    plugins = tmp_path / 'plugins'; folder = plugins / 'provider'; folder.mkdir(parents=True)
    manifest = {'id':'provider','name':'Provider','version':'1','api_version':1,'entry':'plugin.py',
                'requires_modules':['pdfqs_missing_fixture_provider']}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text('def create_plugin(host,parent): return object()\n', encoding='utf-8')
    specs, errors = discover_plugins(plugins); assert not errors
    assert '未安裝' in QuickSign._service_provider_display(specs, 'absent', set())[0]
    assert '已停用' in QuickSign._service_provider_display(specs, 'provider', {'provider'})[0]
    assert '缺少相依元件' in QuickSign._service_provider_display(specs, 'provider', set())[0]
