import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from plugin_host import recover_plugin_updates
from plugin_lifecycle import PluginLifecycleLock


def package(path, version):
    path.mkdir(parents=True)
    (path / 'plugin.json').write_text(json.dumps({'id':'demo','name':'Demo',
        'version':version,'api_version':1,'entry':'plugin.py'}), encoding='utf-8')
    (path / 'plugin.py').write_text('VALUE = ' + repr(version), encoding='utf-8')


@pytest.mark.parametrize('phase, expected', [('old_moved', '1'), ('new_moved', '2')])
def test_recovers_after_real_process_exit_during_swap(tmp_path, phase, expected):
    root = tmp_path / 'plugins'; current = root / 'custom'; package(current, '1')
    source = tmp_path / 'source'; package(source, '2')
    script = '''import os, sys
from pathlib import Path
import plugin_host
original = os.rename
current = Path(sys.argv[3])
def crash(src, dst):
    original(src, dst)
    if ((sys.argv[4] == 'old_moved' and Path(src) == current) or
        (sys.argv[4] == 'new_moved' and Path(dst) == current)):
        os._exit(73)
plugin_host.os.rename = crash
plugin_host.update_plugin(sys.argv[1], sys.argv[2])
'''
    result = subprocess.run([sys.executable, '-c', script, str(source), str(root),
                             str(current), phase], cwd=Path(__file__).resolve().parents[1],
                            timeout=20, capture_output=True, text=True)
    assert result.returncode == 73, result.stderr
    restored, errors = recover_plugin_updates(root)
    assert not errors
    assert restored == (['demo'] if phase == 'old_moved' else [])
    assert json.loads((current / 'plugin.json').read_text())['version'] == expected
    assert not list((root / '.plugin-backups').rglob('recovery.json'))
    if phase == 'new_moved':
        backups = list((root / '.plugin-backups').rglob('plugin.py'))
        assert len(backups) == 1 and backups[0].read_text() == "VALUE = '1'"


def test_recovery_refuses_busy_or_occupied_target(tmp_path):
    root = tmp_path / 'plugins'; root.mkdir()
    record = root / '.plugin-backups' / 'demo' / ('a' * 32); record.mkdir(parents=True)
    package(record / 'plugin', '1')
    (record / 'recovery.json').write_text(json.dumps({'format':1,'id':'demo','destination':'demo'}))
    with PluginLifecycleLock(root, 'demo'):
        recovered, errors = recover_plugin_updates(root)
        assert not recovered and errors and (record / 'plugin').exists()
    (root / 'demo').mkdir()
    recovered, errors = recover_plugin_updates(root)
    assert not recovered and errors and (record / 'plugin').exists()
    assert (root / 'demo').is_dir()
