import json
import tkinter as tk

from quick_sign import QuickSign, toolbar_icon


def test_primary_signing_and_page_icons_have_dark_toolbar_contrast():
    for name in ('seal', 'prev', 'next'):
        image = toolbar_icon(name)
        opaque = [pixel for pixel in image.get_flattened_data() if pixel[3] >= 128]
        assert opaque, name
        assert min(sum(pixel[:3]) for pixel in opaque) < 300, name


def test_extended_declared_icons_render_and_dispatch(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    icons = ('translate','pdf','folder','folder-audit','settings','zoom-in',
             'zoom-out','pointer','mail','prev','next')
    for icon in icons:
        assert toolbar_icon(icon).getbbox(), icon
    folder = tmp_path / 'plugins' / 'icons'; folder.mkdir(parents=True)
    marker = tmp_path / 'called'
    manifest = {'id':'icons', 'name':'Icons', 'version':'1', 'api_version':1,
                'entry':'plugin.py', 'requires_capabilities':['commands.extended_icons'],
                'commands':[{'id':'translate', 'label':'翻譯', 'group':'translation',
                             'surfaces':['toolbar'], 'icon':'translate'},
                            {'id':'audit', 'label':'查驗', 'group':'sign',
                             'surfaces':['toolbar'], 'icon':'folder-audit'}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        f'from pathlib import Path\nclass P:\n def run_command(self,c): Path({str(marker)!r}).write_text(c)\n'
        'def create_plugin(host,parent): return P()\n', encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: folder.parent)
        app._refresh_plugin_toolbar()
        assert len(app._declared_toolbar_buttons) == 2 and not marker.exists()
        translated = next(button for button in app._declared_toolbar_buttons
                          if button.cget('text') == '翻譯')
        assert translated.master is app._toolbar_groups['文件']
        for button in app._declared_toolbar_buttons:
            assert button.cget('image')
            button.invoke()
            assert marker.read_text() in ('translate','audit')
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_preview_group_integrates_toolbar_and_menu(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    folder = tmp_path / 'plugins' / 'previewer'; folder.mkdir(parents=True)
    marker = tmp_path / 'called'
    manifest = {'id':'previewer', 'name':'Previewer', 'version':'1', 'api_version':1,
                'entry':'plugin.py', 'requires_capabilities':['commands.preview_group'],
                'commands':[{'id':'preview', 'label':'預覽處理', 'group':'preview',
                             'surfaces':['toolbar', 'menu'], 'icon':'fit'}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        f'from pathlib import Path\nclass P:\n def run_command(self,c): Path({str(marker)!r}).write_text(c)\n'
        'def create_plugin(host,parent): return P()\n', encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: folder.parent)
        app._refresh_plugin_toolbar()
        assert len(app._declared_toolbar_buttons) == 1 and not marker.exists()
        assert app._declared_toolbar_buttons[0].master is app._toolbar_groups['預覽']
        menu = tk.Menu(root, tearoff=False)
        app._populate_plugin_commands(menu, 'preview')
        assert '預覽處理' in menu.entrycget(0, 'label') and not marker.exists()
        menu.invoke(0)
        assert marker.read_text() == 'preview'
        marker.unlink()
        app._declared_toolbar_buttons[0].invoke()
        assert marker.read_text() == 'preview'
        menu.destroy()
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_toolbar_and_context_are_declared_without_loading(tmp_path, monkeypatch):
    folder = tmp_path / 'example'; folder.mkdir()
    marker = tmp_path / 'run.txt'
    manifest = {'id':'example', 'name':'Example', 'version':'1', 'api_version':1,
                'entry':'plugin.py', 'commands':[{'id':'do', 'label':'範例', 'group':'document',
                    'surfaces':['toolbar', 'context'], 'icon':'editor'}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        f'from pathlib import Path\nclass P:\n def run_command(self, value): Path({str(marker)!r}).write_text(value)\n'
        'def create_plugin(host,parent): return P()\n', encoding='utf-8')
    root=tk.Tk();root.withdraw()
    app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:tmp_path)
        app._refresh_plugin_toolbar()
        assert len(app._declared_toolbar_buttons)==1 and not marker.exists()
        button=app._declared_toolbar_buttons[0]
        assert button.master is app._toolbar_groups['文件']
        menu=tk.Menu(root,tearoff=False)
        app._populate_plugin_commands(menu,None,'context')
        assert '範例' in menu.entrycget(0,'label') and not marker.exists()
        menu.invoke(0)
        assert marker.read_text()=='do'
        marker.unlink()
        app._refresh_plugin_toolbar()
        assert not button.winfo_exists() and len(app._declared_toolbar_buttons)==1
        app._declared_toolbar_buttons[0].invoke()
        assert marker.read_text()=='do'
        (folder/'plugin.json').unlink()
        app._refresh_plugin_toolbar()
        assert not app._declared_toolbar_buttons
        menu.destroy()
    finally:
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
