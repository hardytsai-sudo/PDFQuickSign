import shutil
import json
import hashlib
import time
import tkinter as tk
from pathlib import Path

import pymupdf

from plugin_host import discover_plugins
from quick_sign import QuickSign


def test_installed_compare_receives_selected_pdf_before_notebook_event(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugin_root = tmp_path / 'plugins'
    source = Path(__file__).resolve().parents[1] / 'plugins' / 'document-compare'
    shutil.copytree(source, plugin_root / 'document-compare')
    paths = [tmp_path / 'first.pdf', tmp_path / 'second.pdf']
    for index, path in enumerate(paths):
        with pymupdf.open() as doc:
            doc.new_page().insert_text((50, 50), ('first', 'second')[index]); doc.save(path)
    before = [hashlib.sha256(path.read_bytes()).digest() for path in paths]
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugin_root)
        for path in paths: assert app.add_file(str(path))
        app.tabs.select(app.files[str(paths[0])]['tab']); app.on_tab()
        assert app._plugin_last_document == str(paths[0])
        # Do not pump Tk: this is the interval before NotebookTabChanged fires.
        app.tabs.select(app.files[str(paths[1])]['tab'])
        spec = discover_plugins(plugin_root)[0][0]
        app._open_plugin(spec)
        state = next(iter(app._plugin_tabs.values()))
        assert state['instance'].left.get() == str(paths[1])
        assert state['service'].current_document()['path'] == str(paths[1])
        state['instance'].right.set(str(paths[0])); state['instance'].start()
        deadline = time.monotonic() + 10
        while state['instance'].job and time.monotonic() < deadline:
            root.update(); time.sleep(.02)
        assert not state['instance'].job
        output = state['instance'].output.get('1.0', 'end')
        assert 'first' in output and 'second' in output
        assert before == [hashlib.sha256(path.read_bytes()).digest() for path in paths]
    finally:
        for state in app._plugin_tabs.values(): state['service'].close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_existing_workspace_command_receives_new_document_before_notebook_event(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugin_root = tmp_path / 'plugins'; folder = plugin_root / 'demo'; folder.mkdir(parents=True)
    manifest = {'id':'demo', 'name':'Demo', 'version':'1', 'api_version':1, 'entry':'plugin.py',
                'commands':[{'id':'open', 'label':'Open', 'group':'document',
                             'mode':'workspace', 'requires':'pdf'}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        'class P:\n'
        ' def __init__(self,host): self.host=host; self.paths=[]\n'
        ' def run_command(self,c): self.paths.append(self.host.current_document()["path"])\n'
        ' def on_workspace_command(self,c): self.paths.append(self.host.current_document()["path"])\n'
        'def create_plugin(host,parent): return P(host)\n', encoding='utf-8')
    paths = [tmp_path / 'first.pdf', tmp_path / 'second.pdf']
    for path in paths:
        with pymupdf.open() as doc:
            doc.new_page(); doc.save(path)
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugin_root)
        for path in paths: assert app.add_file(str(path))
        app.tabs.select(app.files[str(paths[0])]['tab']); app.on_tab()
        app._invoke_plugin_command('demo', 'open')
        state = next(iter(app._plugin_tabs.values()))
        app.tabs.select(app.files[str(paths[1])]['tab'])
        app._invoke_plugin_command('demo', 'open')
        assert state['instance'].paths == [str(paths[0]), str(paths[1])]
    finally:
        for state in app._plugin_tabs.values(): state['service'].close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()
