import json
import threading
from types import SimpleNamespace

import pytest

from plugin_host import discover_plugins, load_plugin
from plugin_services import PluginServices


def make_plugin(root, plugin_id, code):
    folder = root / plugin_id; folder.mkdir(parents=True)
    (folder / 'plugin.json').write_text(json.dumps({'id':plugin_id, 'name':plugin_id,
        'version':'1', 'api_version':1, 'entry':'plugin.py'}), encoding='utf-8')
    (folder / 'plugin.py').write_text(code, encoding='utf-8')


def test_two_real_plugins_coordinate_and_provider_closes(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    root = tmp_path / 'plugins'
    make_plugin(root, 'provider', '''class Plugin:
 def __init__(self, host): self.host=host; host.register_service('demo.workflow', self.handle)
 def handle(self, operation, data): return {'operation':operation, 'items':data['items']+[3]}
def create_plugin(host,parent): return Plugin(host)
''')
    make_plugin(root, 'consumer', '''class Plugin:
 def __init__(self, host): self.host=host
 def run(self, data): return self.host.invoke_service('demo.workflow', 'prepare', data)
def create_plugin(host,parent): return Plugin(host)
''')
    specs = {spec.id:spec for spec in discover_plugins(root)[0]}
    app = SimpleNamespace()
    provider = PluginServices(app, 'provider'); consumer = PluginServices(app, 'consumer')
    try:
        load_plugin(specs['provider'], provider, None)
        client = load_plugin(specs['consumer'], consumer, None)
        assert consumer.list_services() == [{'name':'demo.workflow','provider':'provider'}]
        request = {'items':[1, 2]}
        assert client.run(request) == {'operation':'prepare','items':[1, 2, 3]}
        assert request == {'items':[1, 2]}
        with pytest.raises(ValueError, match='已註冊'):
            consumer.register_service('demo.workflow', lambda op, data: {})
        provider.close()
        assert consumer.list_services() == []
        with pytest.raises(RuntimeError, match='未啟用'): client.run(request)
    finally:
        provider.close(); consumer.close()


def test_service_limits_thread_and_failure_handling():
    app = SimpleNamespace()
    provider = PluginServices(app, 'provider'); consumer = PluginServices(app, 'consumer')
    try:
        def broken(op, data): raise ValueError('private-sensitive-value')
        provider.register_service('demo.failure', broken)
        with pytest.raises(RuntimeError) as error:
            consumer.invoke_service('demo.failure', 'run', {})
        assert 'private-sensitive-value' not in str(error.value)
        provider.register_service('demo.echo', lambda op, data: data)
        with pytest.raises(ValueError, match='大小'):
            consumer.invoke_service('demo.echo', 'run', {'large':'x'*70000})
        errors = []
        def worker():
            try: consumer.list_services()
            except RuntimeError as exc: errors.append(str(exc))
        thread = threading.Thread(target=worker); thread.start(); thread.join()
        assert errors and '主執行緒' in errors[0]
        provider.register_service('demo.closing', lambda op, data: (provider.close() or {}))
        with pytest.raises(RuntimeError, match='已關閉'):
            consumer.invoke_service('demo.closing', 'run', {})
    finally:
        provider.close(); consumer.close()
