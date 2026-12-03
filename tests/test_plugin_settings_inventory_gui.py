import tkinter as tk
import json
import shutil
import time
import zipfile
from pathlib import Path

from quick_sign import QuickSign


def test_plugin_inventory_collapses_and_new_widgets_have_wheel_binding(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'
    for index in range(15):
        folder = plugins / f'item{index}'; folder.mkdir(parents=True)
        (folder / 'plugin.json').write_text(json.dumps({'id':f'item{index}','name':f'Item {index}',
            'version':'1','api_version':1,'entry':'plugin.py'}),encoding='utf-8')
        (folder / 'plugin.py').write_text('def create_plugin(host,parent): return object()',encoding='utf-8')
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda:plugins)
        app._select_settings_group('外掛')
        assert len(app._plugin_cards) == 15
        header, body = app._plugin_cards['item0']
        assert not body.winfo_manager() and header.bind('<MouseWheel>')
        header.invoke(); assert body.winfo_manager() == 'pack'
        assert all(not b.winfo_manager() for key, (_, b) in app._plugin_cards.items() if key != 'item0')
        app._refresh_plugin_settings()
        header, body = app._plugin_cards['item0']
        assert body.winfo_manager() == 'pack' and header.bind('<MouseWheel>')
        header.invoke(); assert not body.winfo_manager()
    finally:
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()


def test_copied_plugin_appears_after_refresh_and_missing_manifest_is_reported(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'; plugins.mkdir()
    source = tmp_path / 'source'; source.mkdir()
    (source / 'plugin.json').write_text(json.dumps({'id':'copied','name':'Copied',
        'version':'1','api_version':1,'entry':'plugin.py'}), encoding='utf-8')
    marker=tmp_path/'loaded'
    (source / 'plugin.py').write_text(f'from pathlib import Path\nPath({str(marker)!r}).touch()\n'
        'def create_plugin(host,parent): return object()\n',encoding='utf-8')
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda:plugins)
        app._select_settings_group('外掛')
        shutil.copytree(source, plugins / 'copied')
        (plugins / 'wrong-level').mkdir()
        app._refresh_plugin_settings()
        assert 'copied' in app._plugin_cards and not marker.exists()
        labels=[w.cget('text') for w in app._plugin_settings_list.winfo_children()
                if w.winfo_class() in ('TLabel','Label')]
        assert any('wrong-level' in text and 'plugin.json' in text for text in labels)
    finally:
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()


def test_settings_group_row_controls_and_automatic_detection(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'; plugins.mkdir()
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda:plugins)
        app._plugin_watch_signature = app._plugin_inventory_signature()
        app._select_settings_group('簽署設定')
        app.settings_group.set('外掛')
        app._select_settings_group(app.settings_group.get())
        assert app.settings_tabs.select() == str(app._settings_tab_hosts['外掛'])
        folder=plugins/'demo';folder.mkdir()
        (folder/'plugin.json').write_text(json.dumps({'id':'demo','name':'Demo','version':'1',
            'api_version':1,'entry':'plugin.py'}),encoding='utf-8')
        (folder/'plugin.py').write_text('def create_plugin(host,parent): return object()',encoding='utf-8')
        deadline=time.monotonic()+6
        while 'demo' not in app._plugin_cards and time.monotonic()<deadline:
            root.update(); time.sleep(.03)
        assert 'demo' in app._plugin_cards
        header, body=app._plugin_cards['demo']
        row=header.master
        actions={w.cget('text'):w for w in row.winfo_children() if w.winfo_class()=='TButton'}
        assert {'開啟','停用'} <= set(actions) and '設定' not in actions
        header.invoke(); assert body.winfo_manager()=='pack'
        actions['停用'].invoke()
        header, _ = app._plugin_cards['demo']
        actions={w.cget('text'):w for w in header.master.winfo_children() if w.winfo_class()=='TButton'}
        assert '啟用' in actions and str(actions['開啟'].cget('state'))=='disabled'
    finally:
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()


def test_settings_lists_plugins_without_loading_them():
    root = tk.Tk()
    root.withdraw()
    app = QuickSign(root, dnd_available=False)
    try:
        app._select_settings_group('外掛')
        labels = [str(w.cget('text')) for w in app._plugin_settings_list.winfo_children()
                  if w.winfo_class() in ('TLabel','Label')]
        labels += [str(header.cget('text')) for header, _ in app._plugin_cards.values()]
        assert any('簽署文件管理' in label for label in labels)
        assert any(str(Path(app._plugin_root())) in label for label in labels)
        assert not app._plugin_tabs
    finally:
        root.destroy()
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()


def test_corrupt_manifest_does_not_block_other_plugin_in_settings(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'; good = plugins / 'healthy'; good.mkdir(parents=True)
    (good / 'plugin.json').write_text(json.dumps({'id':'healthy','name':'Healthy',
        'version':'1','api_version':1,'entry':'plugin.py'}), encoding='utf-8')
    (good / 'plugin.py').write_text('def create_plugin(host,parent): return object()', encoding='utf-8')
    bad = plugins / 'deep'; bad.mkdir()
    (bad / 'plugin.json').write_text('{"bad":'+'['*2000+'0'+']'*2000+'}', encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda:plugins)
        app._select_settings_group('外掛')
        labels = [str(w.cget('text')) for w in app._plugin_settings_list.winfo_children()
                  if w.winfo_class() in ('TLabel','Label')]
        labels += [str(header.cget('text')) for header, _ in app._plugin_cards.values()]
        assert any('Healthy' in text for text in labels)
        assert any('描述檔錯誤' in text and 'deep' in text for text in labels)
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_install_update_and_rollback_from_settings(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'
    def archive(version):
        path = tmp_path / (version + '.zip')
        with zipfile.ZipFile(path, 'w') as out:
            out.writestr('plugin.json', json.dumps({'id':'demo','name':'Demo','version':version,
                'api_version':1,'entry':'plugin.py'}))
            out.writestr('plugin.py', 'def create_plugin(host,parent): return object()\n')
        return path
    sources = [str(archive('1')), str(archive('2'))]
    messages, errors = [], []
    monkeypatch.setattr('quick_sign.filedialog.askopenfilename', lambda **kw:sources.pop(0))
    monkeypatch.setattr('quick_sign.messagebox.askyesno', lambda *a, **k:True)
    monkeypatch.setattr('quick_sign.messagebox.showinfo', lambda *a, **k:messages.append(a))
    monkeypatch.setattr('quick_sign.messagebox.showerror', lambda *a, **k:errors.append(a))
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda:plugins)
        app._select_settings_group('外掛')
        def buttons(widget):
            result = []
            for child in widget.winfo_children():
                if child.winfo_class() == 'TButton': result.append(child)
                result.extend(buttons(child))
            return result
        def click(label):
            button = next(w for w in buttons(app._settings_pages['外掛']) if w.cget('text') == label)
            button.invoke()
        def labels():
            return [str(header.cget('text')) for header, _ in app._plugin_cards.values()]
        click('安裝 ZIP')
        assert any('Demo  1' in text for text in labels())
        click('更新 ZIP')
        assert any('Demo  2' in text for text in labels())
        backup = next((plugins / '.plugin-backups' / 'demo').iterdir())
        monkeypatch.setattr('quick_sign.filedialog.askdirectory', lambda **kw:str(backup))
        click('還原更新備份')
        assert any('Demo  1' in text for text in labels())
        assert len(messages) == 3 and not errors
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()
