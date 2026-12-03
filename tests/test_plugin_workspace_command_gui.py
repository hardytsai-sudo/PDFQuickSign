import json
import tkinter as tk
import threading

import pymupdf

from quick_sign import QuickSign


def test_workspace_command_opens_in_host_and_respects_close(tmp_path, monkeypatch):
    folder=tmp_path/'workspace';folder.mkdir()
    marker=tmp_path/'result.txt'
    manifest={'id':'workspace','name':'文件工作頁','version':'1','api_version':1,'entry':'plugin.py',
              'commands':[{'id':'open','label':'開啟工作頁','group':'document',
                           'requires':'pdf','mode':'workspace','surfaces':['toolbar']}]}
    (folder/'plugin.json').write_text(json.dumps(manifest),encoding='utf-8')
    (folder/'plugin.py').write_text(
        'import tkinter as tk\nfrom pathlib import Path\nclass P:\n'
        ' def __init__(self,host,parent):\n  self.host=host;self.allow=False;tk.Label(parent,text="workspace").pack()\n'
        f' def run_command(self,c): Path({str(marker)!r}).write_text(c+":"+self.host.current_document()["name"])\n'
        ' def can_close(self): return self.allow\n'
        ' def close(self): self.host.set_status("workspace closed")\n'
        'def create_plugin(host,parent): return P(host,parent)\n',encoding='utf-8')
    pdf=tmp_path/'document.pdf'
    with pymupdf.open() as doc:doc.new_page();doc.save(pdf)
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:tmp_path)
        app._refresh_plugin_toolbar();assert app.add_file(str(pdf));app.on_tab();root.update()
        app._declared_toolbar_buttons[0].invoke();root.update()
        assert marker.read_text()=='open:document.pdf'
        assert len(app._plugin_tabs)==1 and not app._plugin_command_runs
        tab=next(iter(app._plugin_tabs));state=app._plugin_tabs[tab]
        assert state['frame'].winfo_manager()=='place' and not state['service'].closed
        app.tabs.select(app.files[str(pdf)]['tab']);app.on_tab();root.update()
        app._declared_toolbar_buttons[0].invoke();root.update()
        assert app.tabs.select()==tab and len(app._plugin_tabs)==1
        assert not app._close_plugin(tab)
        state['instance'].allow=True
        assert app._close_plugin(tab) and state['service'].closed
        assert not app._plugin_tabs and str(app.files[str(pdf)]['tab']) in app.tabs.tabs()
    finally:
        for state in app._plugin_tabs.values():state['service'].close()
        for item in app.files.values():item['doc'].close()
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()


def test_failing_workspace_command_closes_instance(tmp_path, monkeypatch):
    folder=tmp_path/'broken';folder.mkdir();marker=tmp_path/'closed'
    manifest={'id':'broken','name':'Broken','version':'1','api_version':1,'entry':'plugin.py',
              'commands':[{'id':'open','label':'Open','group':'document','mode':'workspace'}]}
    (folder/'plugin.json').write_text(json.dumps(manifest),encoding='utf-8')
    (folder/'plugin.py').write_text(
        f'from pathlib import Path\nclass P:\n def run_command(self,c): raise ValueError("fail")\n'
        f' def close(self): Path({str(marker)!r}).touch()\n'
        'def create_plugin(host,parent): return P()\n',encoding='utf-8')
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:tmp_path)
        errors=[];monkeypatch.setattr('quick_sign.messagebox.showerror',lambda *a,**k:errors.append(a))
        app._invoke_plugin_command('broken','open')
        assert marker.exists() and errors and not app._plugin_tabs and not app._plugin_command_runs
    finally:
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()


def test_existing_workspace_receives_opt_in_commands_and_survives_errors(tmp_path, monkeypatch):
    folder = tmp_path / 'multi'; folder.mkdir()
    manifest = {'id': 'multi', 'name': 'Multi', 'version': '1', 'api_version': 1,
                'entry': 'plugin.py', 'commands': [
                    {'id': name, 'label': name, 'group': 'document', 'mode': 'workspace'}
                    for name in ('open', 'other', 'fail')]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        'class P:\n'
        ' def __init__(self): self.calls=[]\n'
        ' def run_command(self,c): self.calls.append(("initial",c))\n'
        ' def on_workspace_command(self,c):\n'
        '  self.calls.append(("existing",c))\n'
        '  if c == "fail": raise ValueError("test failure")\n'
        'def create_plugin(host,parent): return P()\n', encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: tmp_path)
        errors = []
        monkeypatch.setattr('quick_sign.messagebox.showerror', lambda *a, **k: errors.append(a))
        app._invoke_plugin_command('multi', 'open')
        tab = next(iter(app._plugin_tabs)); state = app._plugin_tabs[tab]
        assert 'workspace.command_redispatch' in state['service'].capabilities
        app._invoke_plugin_command('multi', 'other')
        assert state['instance'].calls == [('initial', 'open'), ('existing', 'other')]
        assert len(app._plugin_tabs) == 1 and app.tabs.select() == tab
        app._invoke_plugin_command('multi', 'fail')
        assert errors and 'test failure' in errors[-1][1]
        assert tab in app._plugin_tabs and not state['service'].closed
        app._invoke_plugin_command('multi', 'other')
        assert state['instance'].calls[-1] == ('existing', 'other')
    finally:
        for state in app._plugin_tabs.values(): state['service'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_workspace_background_job_updates_command_availability(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    folder = tmp_path / 'plugins' / 'busy'; folder.mkdir(parents=True)
    manifest = {'id':'busy', 'name':'Busy', 'version':'1', 'api_version':1, 'entry':'plugin.py',
                'commands':[{'id':'open', 'label':'Open', 'group':'document',
                             'mode':'workspace', 'surfaces':['toolbar']}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        'class P:\n'
        ' def __init__(self,host): self.host=host\n'
        ' def run_command(self,c): pass\n'
        ' def start(self,ready,release):\n'
        '  def work(cancel): cancel.report({"index":2,"total":5,"name":"private.pdf"}); ready.set(); release.wait(5); return "done"\n'
        '  self.host.run_background(work,lambda value:None,lambda error:None)\n'
        'def create_plugin(host,parent): return P(host)\n', encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    ready = threading.Event(); release = threading.Event()
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: folder.parent)
        app._refresh_plugin_settings(); button = app._declared_toolbar_buttons[0]
        button.invoke()
        state = next(iter(app._plugin_tabs.values()))
        assert str(button.cget('state')) == 'normal'
        state['instance'].start(ready, release)
        assert ready.wait(3) and str(button.cget('state')) == 'disabled'
        state['service']._poll()
        label = app._plugin_job_controls['busy'][0].get()
        assert '處理第 2／5 項' in label and 'private.pdf' not in label
        release.set()
        for thread in threading.enumerate():
            if thread.name == 'PDFQS-plugin-busy': thread.join(3)
        # Completed worker remains unavailable until its UI callback is consumed.
        assert str(button.cget('state')) == 'disabled'
        state['service']._poll()
        assert str(button.cget('state')) == 'normal'
    finally:
        release.set()
        for state in app._plugin_tabs.values(): state['service'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()
