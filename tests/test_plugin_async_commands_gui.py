import json
import time
import tkinter as tk

from quick_sign import QuickSign


def test_settings_shows_and_cancels_only_selected_plugin(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'
    release = tmp_path / 'release'
    for pid in ('first', 'second'):
        folder = plugins / pid; folder.mkdir(parents=True)
        manifest = {'id':pid,'name':pid,'version':'1','api_version':1,'entry':'plugin.py',
                    'commands':[{'id':'run','label':'run','group':'document'}]}
        (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
        (folder / 'plugin.py').write_text(
            'import time\nfrom pathlib import Path\nclass P:\n'
            ' def __init__(self,host): self.host=host\n'
            ' def run_command(self,c):\n'
            f'  def work(cancel):\n   Path({str(tmp_path / (pid+"_ready"))!r}).touch()\n'
            f'   while not Path({str(release)!r}).exists() and not cancel.is_set(): time.sleep(.01)\n'
            '   return "done"\n'
            '  self.host.run_background(work,lambda value:None,lambda error:None)\n'
            'def create_plugin(host,parent): return P(host)\n',encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda:plugins)
        app._refresh_plugin_settings()
        for pid in ('first','second'): app._invoke_plugin_command(pid,'run')
        first = app._plugin_command_runs['first']['service']
        second = app._plugin_command_runs['second']['service']
        label, button = app._plugin_job_controls['first']
        assert '1 項' in label.get() and str(button.cget('state')) == 'normal'
        button.invoke()
        assert next(iter(first._jobs.values()))[0].is_set()
        assert not next(iter(second._jobs.values()))[0].is_set()
        assert '取消中' in label.get()
        deadline = time.monotonic()+8
        while 'first' in app._plugin_command_runs and time.monotonic()<deadline:
            root.update(); time.sleep(.02)
        assert 'first' not in app._plugin_command_runs and 'second' in app._plugin_command_runs
        assert label.get() == '背景工作：無' and str(button.cget('state')) == 'disabled'
    finally:
        release.touch()
        for plugin_id in list(app._plugin_command_runs): app._finish_plugin_command(plugin_id)
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_command_background_lifetime_and_cancel(tmp_path, monkeypatch):
    folder = tmp_path / 'async-demo'; folder.mkdir()
    manifest = {'id': 'async-demo', 'name': '背景測試', 'version': '1', 'api_version': 1,
                'entry': 'plugin.py', 'commands': [{'id': 'work', 'label': '工作', 'group': 'document'}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    marker = tmp_path / 'outcome.txt'
    (folder / 'plugin.py').write_text(
        'from pathlib import Path\n'
        f'outcome=Path({str(marker)!r})\n'
        'class P:\n'
        ' def __init__(self,host): self.host=host\n'
        ' def run_command(self,command):\n'
        '  def work(cancel):\n'
        '   cancel.wait(0.15)\n'
        '   return "finished"\n'
        '  self.host.run_background(work, lambda value:outcome.write_text(value), lambda e:None)\n'
        ' def close(self):\n'
        '  with outcome.open("a") as f: f.write("|closed")\n'
        'def create_plugin(host,parent): return P(host)\n', encoding='utf-8')
    root=tk.Tk(); root.withdraw()
    app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:tmp_path)
        app._invoke_plugin_command('async-demo','work')
        assert 'async-demo' in app._plugin_command_runs and not marker.exists()
        deadline=time.monotonic()+4
        while app._plugin_command_runs and time.monotonic()<deadline:
            root.update(); time.sleep(.02)
        assert not app._plugin_command_runs
        assert marker.read_text()=='finished|closed'
        marker.unlink()
        app._invoke_plugin_command('async-demo','work')
        state=app._plugin_command_runs['async-demo']
        monkeypatch.setattr('quick_sign.messagebox.askyesno', lambda *args, **kwargs: False)
        app.close()
        assert root.winfo_exists() and not state['service'].closed
        app._cancel_plugin_commands()
        deadline=time.monotonic()+4
        while app._plugin_command_runs and time.monotonic()<deadline:
            root.update(); time.sleep(.02)
        assert not app._plugin_command_runs and state['service'].closed
        assert marker.read_text()=='|closed'
        time.sleep(.2); root.update()
        assert marker.read_text()=='|closed'
    finally:
        for plugin_id in list(app._plugin_command_runs): app._finish_plugin_command(plugin_id)
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_cancel_waits_for_uncooperative_worker_before_reload(tmp_path, monkeypatch):
    folder=tmp_path/'slow';folder.mkdir()
    manifest={'id':'slow','name':'Slow','version':'1','api_version':1,'entry':'plugin.py',
              'commands':[{'id':'work','label':'Work','group':'document','surfaces':['toolbar']}]}
    (folder/'plugin.json').write_text(json.dumps(manifest),encoding='utf-8')
    marker=tmp_path/'result.txt';release=tmp_path/'release';ready=tmp_path/'ready'
    (folder/'plugin.py').write_text(
        'import time\nfrom pathlib import Path\n'
        f'outcome=Path({str(marker)!r}); release=Path({str(release)!r}); ready=Path({str(ready)!r})\n'
        'class P:\n'
        ' def __init__(self,host): self.host=host\n'
        ' def run_command(self,command):\n'
        '  def work(cancel):\n'
        '   ready.touch()\n'
        '   while not release.exists(): time.sleep(.02)\n'
        '   return "late"\n'
        '  self.host.run_background(work, lambda value:outcome.write_text(value), lambda e:None)\n'
        ' def close(self): outcome.write_text("closed")\n'
        'def create_plugin(host,parent): return P(host)\n',encoding='utf-8')
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:tmp_path)
        monkeypatch.setattr('quick_sign.messagebox.showwarning',lambda *a,**k:None)
        app._refresh_plugin_toolbar();app._invoke_plugin_command('slow','work')
        deadline=time.monotonic()+4
        while not ready.exists() and time.monotonic()<deadline:time.sleep(.01)
        assert ready.exists()
        state=app._plugin_command_runs['slow']
        app._cancel_plugin_commands();root.update()
        assert 'slow' in app._plugin_command_runs and not state['service'].closed
        assert str(app._declared_toolbar_buttons[0].cget('state'))=='disabled'
        assert not app._set_plugin_enabled('slow')
        app._invoke_plugin_command('slow','work')
        assert not marker.exists() and app._plugin_command_runs['slow'] is state
        release.touch()
        deadline=time.monotonic()+4
        while app._plugin_command_runs and time.monotonic()<deadline:
            root.update();time.sleep(.02)
        assert not app._plugin_command_runs and marker.read_text()=='closed'
        root.update()
        assert str(app._declared_toolbar_buttons[0].cget('state'))=='normal'
    finally:
        release.touch()
        for plugin_id in list(app._plugin_command_runs):app._finish_plugin_command(plugin_id)
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()


def test_closing_workspace_blocks_reload_until_worker_exits(tmp_path, monkeypatch):
    folder=tmp_path/'workspace';folder.mkdir()
    manifest={'id':'workspace','name':'Workspace','version':'1','api_version':1,'entry':'plugin.py',
              'commands':[{'id':'open','label':'Open','group':'document','mode':'workspace','surfaces':['toolbar']}]}
    (folder/'plugin.json').write_text(json.dumps(manifest),encoding='utf-8')
    marker=tmp_path/'late.txt';release=tmp_path/'release';ready=tmp_path/'ready'
    (folder/'plugin.py').write_text(
        'import time\nfrom pathlib import Path\nclass P:\n'
        ' def __init__(self,host): self.host=host\n'
        ' def run_command(self,c):\n'
        f'  def work(cancel):\n   Path({str(ready)!r}).touch()\n   while not Path({str(release)!r}).exists(): time.sleep(.02)\n   return "late"\n'
        f'  self.host.run_background(work,lambda v:Path({str(marker)!r}).write_text(v),lambda e:None)\n'
        ' def close(self): pass\n'
        'def create_plugin(host,parent): return P(host)\n',encoding='utf-8')
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:tmp_path)
        monkeypatch.setattr('quick_sign.messagebox.showwarning',lambda *a,**k:None)
        app._refresh_plugin_toolbar();app._invoke_plugin_command('workspace','open');root.update()
        deadline=time.monotonic()+4
        while not ready.exists() and time.monotonic()<deadline:time.sleep(.01)
        assert ready.exists()
        tab=next(iter(app._plugin_tabs))
        monkeypatch.setattr('quick_sign.messagebox.askyesno',lambda *a,**k:False)
        assert not app._close_plugin(tab) and tab in app._plugin_tabs
        app.close()
        assert root.winfo_exists() and tab in app._plugin_tabs
        monkeypatch.setattr('quick_sign.messagebox.askyesno',lambda *a,**k:True)
        assert app._close_plugin(tab)
        app._invoke_plugin_command('workspace','open')
        assert not app._plugin_tabs and str(app._declared_toolbar_buttons[0].cget('state'))=='disabled'
        assert not app._set_plugin_enabled('workspace')
        release.touch()
        deadline=time.monotonic()+4
        while str(app._declared_toolbar_buttons[0].cget('state'))=='disabled' and time.monotonic()<deadline:
            root.update();time.sleep(.02)
        assert str(app._declared_toolbar_buttons[0].cget('state'))=='normal' and not marker.exists()
    finally:
        release.touch()
        for tab in list(app._plugin_tabs):app._close_plugin(tab,check=False)
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
