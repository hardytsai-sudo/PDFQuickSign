import hashlib
import json

import pytest

from plugin_host import PluginError, discover_plugins, install_plugin, load_plugin


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _bundled_plugin(root):
    folder = root / 'runtime-demo'
    runtime = folder / 'runtime' / 'python'
    runtime.mkdir(parents=True)
    payload = b'VALUE = "private runtime loaded"\n'
    (runtime / 'private_dep.py').write_bytes(payload)
    (folder / 'runtime.sha256').write_text(
        _digest(payload) + '  runtime/python/private_dep.py\n', encoding='utf-8')
    manifest = {
        'id':'runtime-demo', 'name':'Runtime Demo', 'version':'1',
        'api_version':1, 'entry':'plugin.py',
        'requires_capabilities':['runtime.integrity', 'runtime.bundled'],
        'runtime':{'mode':'bundled', 'python_paths':['runtime/python'],
                   'dll_paths':[], 'integrity':'runtime.sha256'},
    }
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        'import private_dep\ndef create_plugin(host,parent): return private_dep.VALUE\n',
        encoding='utf-8')
    return folder


def test_installs_verifies_and_loads_bundled_runtime(tmp_path):
    source = _bundled_plugin(tmp_path / 'source')
    reviewed = []
    destination = install_plugin(source, tmp_path / 'installed',
                                 confirm=lambda info: reviewed.append(info) or True)
    assert destination.name == 'runtime-demo'
    assert reviewed[0]['runtime']['mode'] == 'bundled'
    assert reviewed[0]['runtime']['files'] == 1
    specs, errors = discover_plugins(tmp_path / 'installed')
    assert not errors
    assert load_plugin(specs[0], None, None) == 'private runtime loaded'


def test_runtime_tamper_is_blocked_before_plugin_executes(tmp_path):
    source = _bundled_plugin(tmp_path / 'source')
    marker = tmp_path / 'executed'
    (source / 'plugin.py').write_text(
        f'from pathlib import Path\nPath({str(marker)!r}).touch()\n'
        'def create_plugin(host,parent): return object()\n', encoding='utf-8')
    spec = discover_plugins(tmp_path / 'source')[0][0]
    (source / 'runtime' / 'python' / 'private_dep.py').write_text('VALUE="changed"\n', encoding='utf-8')
    with pytest.raises(PluginError, match='雜湊不符'):
        load_plugin(spec, None, None)
    assert not marker.exists()


def test_runtime_requires_new_host_capability_declarations(tmp_path):
    source = _bundled_plugin(tmp_path / 'source')
    manifest = json.loads((source / 'plugin.json').read_text(encoding='utf-8'))
    manifest['requires_capabilities'] = []
    (source / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    specs, errors = discover_plugins(tmp_path / 'source')
    assert not specs and errors and 'runtime mode must declare capabilities' in errors[0]


def test_worker_package_is_verified_as_an_opaque_runtime(tmp_path):
    folder = tmp_path / 'worker'; (folder / 'runtime').mkdir(parents=True)
    worker = b'MZ-test-worker'
    (folder / 'runtime' / 'worker.exe').write_bytes(worker)
    (folder / 'runtime.sha256').write_text(
        _digest(worker) + '  runtime/worker.exe\n', encoding='utf-8')
    manifest = {'id':'worker', 'name':'Worker', 'version':'1', 'api_version':1,
        'entry':'plugin.py',
        'requires_capabilities':['runtime.integrity', 'runtime.worker_package'],
        'runtime':{'mode':'worker', 'worker':'runtime/worker.exe', 'integrity':'runtime.sha256'}}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text('def create_plugin(host,parent): return object()\n', encoding='utf-8')
    seen = []
    assert install_plugin(folder, tmp_path / 'installed',
                          confirm=lambda info: seen.append(info) or True)
    assert seen[0]['runtime'] == {'mode':'worker', 'files':1, 'bytes':len(worker)}
