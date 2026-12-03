import json
import tkinter as tk

import pymupdf

from quick_sign import QuickSign


def test_editor_context_applies_edit_before_plugin_reads_document(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    source = tmp_path / 'source.pdf'
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72,72), 'original'); doc.save(source)
    original = source.read_bytes()
    plugins = tmp_path / 'plugins'; folder = plugins / 'demo'; folder.mkdir(parents=True)
    marker = tmp_path / 'result.txt'
    manifest = {'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
        'commands':[{'id':'read','label':'讀取文件','group':'document',
                     'requires':'pdf','surfaces':['context']}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        'from pathlib import Path\nclass Plugin:\n'
        ' def __init__(self,host): self.host=host\n'
        f' def run_command(self,cmd): Path({str(marker)!r}).write_text(self.host.read_pdf_page()["text"],encoding="utf-8")\n'
        'def create_plugin(host,parent): return Plugin(host)\n', encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        assert app.add_file(str(source)); app.on_tab()
        editor = app.open_pdf_editor(); assert editor is not None
        editor.session.insert_text(0, 72, 110, 'new-content')
        menu = tk.Menu(root, tearoff=False)
        editor._plugin_context_callback(menu)
        assert menu.entrycget(0, 'state') == 'normal'
        monkeypatch.setattr('quick_sign.messagebox.askyesno', lambda *a, **k: False)
        menu.invoke(0)
        assert app._pdf_editor is editor and not marker.exists()
        monkeypatch.setattr('quick_sign.messagebox.askyesno', lambda *a, **k: True)
        menu.invoke(0)
        assert app._pdf_editor is None and 'new-content' in marker.read_text(encoding='utf-8')
        assert source.read_bytes() == original and app._plugin_last_document == app.active
        menu.destroy()
    finally:
        if app._pdf_editor is not None: app._pdf_editor._close_editor()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_editor_selected_text_is_scoped_to_invocation_and_revision(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    source = tmp_path / 'source.pdf'
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72,72), 'selected text'); doc.save(source)
    plugins = tmp_path / 'plugins'; folder = plugins / 'demo'; folder.mkdir(parents=True)
    marker = tmp_path / 'result.json'
    manifest = {'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
        'commands':[{'id':'read','label':'選取範圍','group':'document','requires':'pdf',
                     'requires_selection':True,'surfaces':['context']}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        'import json\nfrom pathlib import Path\nclass Plugin:\n'
        ' def __init__(self,host): self.host=host\n'
        f' def run_command(self,cmd): Path({str(marker)!r}).write_text(json.dumps(self.host.get_invocation_context()),encoding="utf-8")\n'
        'def create_plugin(host,parent): return Plugin(host)\n', encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        assert app.add_file(str(source)); app.on_tab()
        editor = app.open_pdf_editor(); assert editor is not None
        editor.render()
        menu = tk.Menu(root, tearoff=False); editor._plugin_context_callback(menu)
        assert menu.entrycget(0, 'state') == 'disabled'
        menu.destroy()
        editor.selected = [next(i for i, obj in enumerate(editor._objects) if obj.get('kind') == 'text')]
        expected = editor.plugin_selection()
        menu = tk.Menu(root, tearoff=False); editor._plugin_context_callback(menu); menu.invoke(0)
        result = json.loads(marker.read_text(encoding='utf-8'))
        assert result['selection'] == expected and result['selection']['items'][0]['text']
        assert len(result['revision']) == 64 and len(result['document_token']) == 64
        assert source.is_file() and app._pdf_editor is None
        menu.destroy()
    finally:
        if app._pdf_editor is not None: app._pdf_editor._close_editor()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_selection_command_rejects_stale_context_without_running(tmp_path, monkeypatch):
    from plugin_services import PluginServices
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    source = tmp_path / 'source.pdf'
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72,72), 'original'); doc.save(source)
    plugins = tmp_path / 'plugins'; folder = plugins / 'demo'; folder.mkdir(parents=True)
    marker = tmp_path / 'executed'
    manifest = {'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
        'commands':[{'id':'read','label':'選取','group':'document','requires':'pdf',
                     'requires_selection':True,'surfaces':['context']}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        f'from pathlib import Path\nPath({str(marker)!r}).touch()\ndef create_plugin(host,parent): return object()\n', encoding='utf-8')
    warnings = []
    monkeypatch.setattr('quick_sign.messagebox.showwarning', lambda *a, **k:warnings.append(a))
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    service = PluginServices(app, 'test')
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        assert app.add_file(str(source)); app.on_tab()
        item = app.files[str(source)]
        item['doc'][0].insert_text((72,100), 'first')
        snapshot = service.read_pdf_snapshot()
        context = {'document_token':snapshot['document']['token'], 'revision':snapshot['revision'],
                   'selection':{'page':0,'coordinate_space':'display_points',
                                'items':[{'kind':'text','rect':[0,0,10,10],'text':'original'}]}}
        item['doc'][0].insert_text((72,130), 'second')
        app._invoke_plugin_command('demo','read',invocation_context=context)
        assert warnings and '已變更' in warnings[-1][1] and not marker.exists()
        app._invoke_plugin_command('demo','read')
        assert '先選取物件' in warnings[-1][1] and not marker.exists()
    finally:
        service.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_existing_workspace_receives_new_editor_selection(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    source = tmp_path / 'source.pdf'
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72,72), 'first second'); doc.save(source)
    plugins = tmp_path / 'plugins'; folder = plugins / 'demo'; folder.mkdir(parents=True)
    manifest = {'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
        'commands':[{'id':'read','label':'選取','group':'document','requires':'pdf',
                     'surfaces':['context'],'mode':'workspace'}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        'class Plugin:\n def __init__(self,host):\n  self.host=host; self.events=[]\n'
        '  host.subscribe("invocation_context_changed",self.events.append)\n'
        ' def run_command(self,cmd): self.first=self.host.get_invocation_context()\n'
        'def create_plugin(host,parent): return Plugin(host)\n', encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        assert app.add_file(str(source)); app.on_tab()
        editor = app.open_pdf_editor(); editor.render()
        editor.selected = [next(i for i, obj in enumerate(editor._objects) if obj.get('kind') == 'text')]
        menu = tk.Menu(root, tearoff=False); editor._plugin_context_callback(menu); menu.invoke(0); menu.destroy()
        state = next(iter(app._plugin_tabs.values())); instance = state['instance']
        assert instance.first['selection']['items']
        app.tabs.select(app.files[app.active]['tab']); app.on_tab()
        editor = app.open_pdf_editor(); editor.render()
        editor.selected = [next(i for i, obj in enumerate(editor._objects) if obj.get('kind') == 'text')]
        menu = tk.Menu(root, tearoff=False); editor._plugin_context_callback(menu); menu.invoke(0); menu.destroy()
        assert len(instance.events) == 1 and instance.events[0]['selection']['items']
        assert app.tabs.select() in app._plugin_tabs
    finally:
        if app._pdf_editor is not None: app._pdf_editor._close_editor()
        for tab in list(app._plugin_tabs): app._close_plugin(tab, check=False)
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()
