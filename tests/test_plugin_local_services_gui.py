import json
import tkinter as tk
import threading

import pytest

from plugin_host import discover_plugins
from quick_sign import QuickSign


def test_services_integrate_two_workspace_plugins(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'
    codes = {
        'provider': '''class Plugin:
 def __init__(self, host): host.register_service('example.workflow_v1', self.handle)
 def handle(self, op, data): return {'status':'ready','count':data['count']}
def create_plugin(host,parent): return Plugin(host)
''',
        'consumer': '''class Plugin:
 def __init__(self, host): self.host=host
 def query(self): return self.host.invoke_service('example.workflow_v1','prepare',{'count':2})
def create_plugin(host,parent): return Plugin(host)
'''}
    for plugin_id, code in codes.items():
        folder = plugins / plugin_id; folder.mkdir(parents=True)
        (folder / 'plugin.json').write_text(json.dumps({'id':plugin_id, 'name':plugin_id,
            'version':'1','api_version':1,'entry':'plugin.py'}), encoding='utf-8')
        (folder / 'plugin.py').write_text(code, encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        specs = {spec.id:spec for spec in discover_plugins(plugins)[0]}
        app._open_plugin(specs['provider']); app._open_plugin(specs['consumer'])
        states = {state['id']:(tab, state) for tab, state in app._plugin_tabs.items()}
        assert set(states) == {'provider','consumer'}
        client = states['consumer'][1]['instance']
        assert client.query() == {'status':'ready','count':2}
        assert app._close_plugin(states['provider'][0])
        with pytest.raises(RuntimeError, match='未啟用'): client.query()
    finally:
        for tab in list(app._plugin_tabs): app._close_plugin(tab, check=False)
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_provider_close_waits_for_async_service(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'
    codes = {
        'provider': '''import threading
class Plugin:
 def __init__(self,host):
  self.ready=threading.Event(); self.release=threading.Event()
  host.register_async_service('example.async_v1', self.handle)
 def handle(self,op,data,cancel): self.ready.set(); self.release.wait(5); return {'ok':True}
def create_plugin(host,parent): return Plugin(host)
''',
        'consumer': '''class Plugin:
 def __init__(self,host): self.host=host; self.results=[]
 def run(self): return self.host.invoke_service_async('example.async_v1','run',{},self.results.append,self.results.append,on_cancelled=lambda:self.results.append('cancelled'))
def create_plugin(host,parent): return Plugin(host)
'''}
    for plugin_id, code in codes.items():
        folder = plugins / plugin_id; folder.mkdir(parents=True)
        (folder / 'plugin.json').write_text(json.dumps({'id':plugin_id, 'name':plugin_id,
            'version':'1','api_version':1,'entry':'plugin.py'}), encoding='utf-8')
        (folder / 'plugin.py').write_text(code, encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    monkeypatch.setattr('quick_sign.messagebox.askyesno', lambda *a, **k: True)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        specs = {spec.id:spec for spec in discover_plugins(plugins)[0]}
        app._open_plugin(specs['provider']); app._open_plugin(specs['consumer'])
        states = {state['id']:(tab, state) for tab, state in app._plugin_tabs.items()}
        provider = states['provider'][1]['instance']; client = states['consumer'][1]['instance']
        job = client.run(); assert provider.ready.wait(2)
        assert not app._close_plugin(states['provider'][0])
        assert states['consumer'][1]['service']._jobs[job][0].is_set()
        assert states['provider'][0] in app._plugin_tabs
        provider.release.set()
        for thread in threading.enumerate():
            if thread.name == 'PDFQS-plugin-consumer': thread.join(3)
        states['consumer'][1]['service']._poll()
        assert client.results == ['cancelled']
        assert app._close_plugin(states['provider'][0])
    finally:
        for tab in list(app._plugin_tabs): app._close_plugin(tab, check=False)
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()
