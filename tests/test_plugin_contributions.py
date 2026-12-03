import json
from pathlib import Path

from plugin_host import discover_plugins


def test_commands_are_validated_without_importing_plugin(tmp_path):
    folder = tmp_path / 'demo'
    folder.mkdir()
    marker = tmp_path / 'executed'
    (folder / 'plugin.py').write_text(f'from pathlib import Path\nPath({str(marker)!r}).touch()\n', encoding='utf-8')
    manifest = {'id': 'demo', 'name': 'Demo', 'version': '1', 'api_version': 1,
                'entry': 'plugin.py', 'commands': [{'id': 'compare', 'label': '比較', 'group': 'document'}]}
    path = folder / 'plugin.json'
    path.write_text(json.dumps(manifest), encoding='utf-8')
    specs, errors = discover_plugins(tmp_path)
    assert not errors and specs[0].commands[0].id == 'compare'
    assert not marker.exists()
    manifest['commands'].append(manifest['commands'][0])
    path.write_text(json.dumps(manifest), encoding='utf-8')
    specs, errors = discover_plugins(tmp_path)
    assert not specs and errors and not marker.exists()
    manifest['commands'] = [{'id':'compare', 'label':'比較', 'group':'document',
                             'surfaces':['toolbar', 'bogus']}]
    path.write_text(json.dumps(manifest), encoding='utf-8')
    specs, errors = discover_plugins(tmp_path)
    assert not specs and errors and not marker.exists()


def test_external_command_is_discoverable_but_not_listed_in_document_menu(tmp_path, monkeypatch):
    import tkinter as tk
    from quick_sign import QuickSign
    folder = tmp_path / 'external-demo'
    folder.mkdir()
    manifest = {'id': 'external-demo', 'name': 'External Demo', 'version': '1', 'api_version': 1,
                'entry': 'plugin.py', 'commands': [{'id': 'manage', 'label': '管理',
                'group': 'document', 'requires': 'none', 'surfaces': ['external']}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        'class P:\n def run_command(self, value): pass\n def close(self): pass\n'
        'def create_plugin(host, parent): return P()\n', encoding='utf-8')
    specs, errors = discover_plugins(tmp_path)
    assert not errors and specs[0].commands[0].surfaces == ('external',)
    root = tk.Tk(); root.withdraw()
    app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: tmp_path)
        menu = tk.Menu(root, tearoff=False)
        app._populate_plugin_commands(menu, 'document')
        assert menu.entrycget(0, 'label') == '沒有已宣告的命令'
        menu.destroy()
        local_menu = tk.Menu(root, tearoff=False)
        app._populate_plugin_menu(local_menu)
        labels = [local_menu.entrycget(index, 'label') for index in range(local_menu.index('end') + 1)
                  if local_menu.type(index) != 'separator']
        assert not any('External Demo' in label for label in labels)
        assert '沒有可用外掛' in labels
        local_menu.destroy()
    finally:
        root.destroy()
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()
def test_declared_command_is_dispatched_and_resources_closed(tmp_path, monkeypatch):
    import tkinter as tk
    from quick_sign import QuickSign
    folder = tmp_path / 'demo'
    folder.mkdir()
    marker = tmp_path / 'result.txt'
    manifest = {'id': 'demo', 'name': 'Demo', 'version': '1', 'api_version': 1,
                'entry': 'plugin.py', 'commands': [{'id': 'compare', 'label': '比較', 'group': 'document'}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        f'from pathlib import Path\nclass P:\n def run_command(self, value): Path({str(marker)!r}).write_text(value)\n'
        ' def close(self): pass\ndef create_plugin(host, parent): return P()\n', encoding='utf-8')
    root = tk.Tk(); root.withdraw()
    app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: tmp_path)
        menu = tk.Menu(root, tearoff=False)
        app._populate_plugin_commands(menu, 'document')
        assert not marker.exists()
        menu.invoke(0)
        assert marker.read_text() == 'compare'
        assert not app._plugin_tabs
        menu.destroy()
    finally:
        root.destroy()
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()
