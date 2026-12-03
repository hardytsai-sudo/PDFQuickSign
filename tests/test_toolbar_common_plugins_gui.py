import json
import tkinter as tk

from plugin_host import discover_plugins, missing_plugin_modules, plugin_toolbar_preferences
from quick_sign import QuickSign, THEME_PALETTES


def test_toolbar_keeps_common_actions_and_moves_extra_plugins_to_more(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
    plugin_root=tmp_path/'plugins';plugin_root.mkdir()
    folder=plugin_root/'demo';folder.mkdir();marker=tmp_path/'executed'
    manifest={'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
              'commands':[{'id':f'command-{n}','label':f'命令 {n}','group':'document',
                           'surfaces':['toolbar'],'prominence':'more' if n==4 else 'common'}
                          for n in range(1,5)]}
    (folder/'plugin.json').write_text(json.dumps(manifest),encoding='utf-8')
    (folder/'plugin.py').write_text(f'from pathlib import Path\nPath({str(marker)!r}).touch()\ndef create_plugin(host,parent):return object()\n',encoding='utf-8')
    calls=[]
    monkeypatch.setattr(QuickSign,'save_current',lambda self:calls.append('save'))
    monkeypatch.setattr(QuickSign,'open_pdf_editor',lambda self:calls.append('edit'))
    monkeypatch.setattr(QuickSign,'sign_active_document',lambda self:calls.append('sign'))
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:plugin_root)
        app._refresh_plugin_toolbar()
        assert [button.cget('text') for button in app._declared_toolbar_buttons]==['命令 1','命令 2']
        order=app._toolbar_groups['文件'].pack_slaves()
        assert all(order.index(button)<order.index(app._plugin_group_more_buttons['文件'])
                   for button in app._declared_toolbar_buttons)
        assert not marker.exists()
        menu=tk.Menu(root,tearoff=False);app._populate_plugin_commands(menu,'document')
        labels=[menu.entrycget(i,'label') for i in range(menu.index('end')+1)]
        assert any('命令 3' in label for label in labels) and any('命令 4' in label for label in labels)
        import pymupdf
        pdf=tmp_path/'sample.pdf'
        with pymupdf.open() as doc: doc.new_page(); doc.save(pdf)
        assert app.add_file(str(pdf)); app.on_tab()
        for button in (app._quick_save_button,app._quick_edit_button,app._quick_sign_button):
            assert button.winfo_manager()=='pack';button.invoke()
        assert calls==['save','edit','sign']
        assert app.reply_menu.entrycget(app._reply_menu_index,'state')=='disabled'
        app.theme_choice.set('暖陽橘');app._switch_theme(persist=False)
        assert str(app.reply_menu.cget('background'))==THEME_PALETTES['暖陽橘']['panel']
        import outlook_bridge
        monkeypatch.setattr(outlook_bridge,'save_mail_documents',lambda *_:['fake.pdf'])
        monkeypatch.setattr(app,'open_document',lambda _:True)
        assert app._open_mail_session(object(),'entry','store')
        assert app.reply_menu.entrycget(app._reply_menu_index,'state')=='normal'
        assert app.reply_menu.entrycget(app._reply_all_menu_index,'state')=='normal'
        assert app.reply_menu.entrycget(app._reply_cancel_menu_index,'state')=='normal'
        menu.destroy()
    finally:
        for item in app.files.values(): item['doc'].close()
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()


def test_missing_dependency_is_diagnosed_without_loading(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
    folder=tmp_path/'demo';folder.mkdir();marker=tmp_path/'executed'
    manifest={'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
              'requires_modules':['pdfqs_missing_fixture_8927'],
              'commands':[{'id':'run','label':'Run','group':'document','surfaces':['toolbar']}]}
    path=folder/'plugin.json';path.write_text(json.dumps(manifest),encoding='utf-8')
    (folder/'plugin.py').write_text(f'from pathlib import Path\nPath({str(marker)!r}).touch()\ndef create_plugin(host,parent):return object()\n',encoding='utf-8')
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:tmp_path)
        app._refresh_plugin_settings()
        spec=discover_plugins(tmp_path)[0][0]
        assert missing_plugin_modules(spec)==('pdfqs_missing_fixture_8927',)
        assert not marker.exists() and not app._declared_toolbar_buttons
        menu=tk.Menu(root,tearoff=False);app._populate_plugin_commands(menu,'document')
        assert menu.entrycget(0,'state')=='disabled' and '缺少元件' in menu.entrycget(0,'label')
        warnings=[];monkeypatch.setattr('quick_sign.messagebox.showwarning',lambda *a,**k:warnings.append(a))
        app._invoke_plugin_command('demo','run')
        assert warnings and not marker.exists()
        labels=[str(w.cget('text')) for w in app._plugin_cards['demo'][1].winfo_children()
                if w.winfo_class() in ('TLabel','Label')]
        assert any('pdfqs_missing_fixture_8927' in label for label in labels)
        menu.destroy()
        manifest['requires_modules']=['not.valid']
        path.write_text(json.dumps(manifest),encoding='utf-8')
        assert discover_plugins(tmp_path)[1]
    finally:
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()


def test_user_selects_common_plugin_actions_and_preserves_preferences(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'; folder = plugins / 'demo'; folder.mkdir(parents=True)
    manifest = {'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
        'commands':[{'id':f'command-{n}','label':f'命令 {n}','group':'document',
                     'surfaces':['toolbar'],'prominence':'more' if n==4 else 'common'} for n in range(1,5)]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text('def create_plugin(host,parent): return object()\n', encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        warnings = []
        monkeypatch.setattr('quick_sign.messagebox.showwarning', lambda *a, **k: warnings.append(a))
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        app._refresh_plugin_settings()
        assert app._plugin_toolbar_vars[('demo','command-1')].get()
        app._set_plugin_toolbar_preference('demo','command-4',True)
        assert set(button.cget('text') for button in app._declared_toolbar_buttons) == {'命令 1','命令 4'}
        assert plugin_toolbar_preferences()['demo:command-4'] is True
        assert app._plugin_toolbar_vars[('demo','command-4')].get()
        app._set_plugin_toolbar_preference('demo','command-2',True)
        app._set_plugin_toolbar_preference('demo','command-3',True)
        assert warnings and '最多固定兩個' in warnings[-1][1]
        assert 'demo:command-3' not in plugin_toolbar_preferences()
        app._set_plugin_toolbar_preference('demo','command-1',False)
        assert set(button.cget('text') for button in app._declared_toolbar_buttons) == {'命令 2','命令 4'}
        app._refresh_plugin_settings()
        assert not app._plugin_toolbar_vars[('demo','command-1')].get()
        assert app._plugin_toolbar_vars[('demo','command-4')].get()
        menu = tk.Menu(root, tearoff=False); app._populate_plugin_commands(menu,'document')
        labels = [menu.entrycget(i,'label') for i in range(menu.index('end')+1)]
        assert any('命令 1' in label for label in labels)
        assert any('命令 3' in label for label in labels)
        menu.destroy()
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_invalid_toolbar_preferences_are_not_overwritten(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'; folder = plugins / 'demo'; folder.mkdir(parents=True)
    manifest = {'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
        'commands':[{'id':'run','label':'執行','group':'document','surfaces':['toolbar']}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text('def create_plugin(host,parent): return object()\n', encoding='utf-8')
    settings = tmp_path / 'local' / 'PDFQuickSign' / 'plugin_settings' / '__host_plugin_toolbar.json'
    settings.parent.mkdir(parents=True); settings.write_text('{broken', encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        app._refresh_plugin_settings()
        assert [button.cget('text') for button in app._declared_toolbar_buttons] == ['執行']
        assert settings.read_text() == '{broken'
        labels = [str(child.cget('text')) for child in app._plugin_settings_list.winfo_children()
                  if child.winfo_class() in ('TLabel', 'Label')]
        assert any('設定無法讀取' in label for label in labels)
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_settings_shows_plugin_entry_import_diagnostic(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'; folder = plugins / 'demo'; folder.mkdir(parents=True)
    (folder / 'plugin.json').write_text(json.dumps({'id':'demo','name':'Demo','version':'1',
        'api_version':1,'entry':'plugin.py'}), encoding='utf-8')
    (folder / 'plugin.py').write_text('from plugin.core import example\n', encoding='utf-8')
    (folder / 'plugin').mkdir()
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        app._refresh_plugin_settings()
        labels = [str(child.cget('text')) for child in app._plugin_cards['demo'][1].winfo_children()
                  if child.winfo_class() in ('TLabel','Label')]
        assert any('相容性提示' in label and '相對匯入' in label for label in labels)
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()
