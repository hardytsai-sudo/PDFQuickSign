import json
import subprocess
import sys
from pathlib import Path

from plugin_lifecycle import PluginLifecycleLock
from plugin_lifecycle import PluginLockBusy
import pytest


def test_process_lock_shares_reads_and_blocks_maintenance(tmp_path):
    root = Path(__file__).resolve().parents[1]
    script = ('import sys\nfrom plugin_lifecycle import PluginLifecycleLock, PluginLockBusy\n'
              'try:\n lock=PluginLifecycleLock(sys.argv[1], "example", sys.argv[2]=="exclusive")\n'
              'except PluginLockBusy: sys.exit(23)\n'
              'else: lock.close()\n')
    def child(mode):
        return subprocess.run([sys.executable, '-c', script, str(tmp_path), mode],
                              cwd=root, timeout=15, capture_output=True, text=True)
    with PluginLifecycleLock(tmp_path, 'example'):
        shared = child('shared')
        assert shared.returncode == 0, shared.stderr
        blocked = child('exclusive')
        assert blocked.returncode == 23, blocked.stderr
    allowed = child('exclusive')
    assert allowed.returncode == 0, allowed.stderr
    with PluginLifecycleLock(tmp_path, 'example', exclusive=True):
        blocked = child('shared')
        assert blocked.returncode == 23, blocked.stderr


def test_loaded_plugin_remains_locked_until_host_process_exits(tmp_path):
    plugins = tmp_path / 'plugins'; folder = plugins / 'example'; folder.mkdir(parents=True)
    (folder / 'plugin.json').write_text(json.dumps({'id':'example', 'name':'Example',
        'version':'1', 'api_version':1, 'entry':'plugin.py'}), encoding='utf-8')
    (folder / 'plugin.py').write_text('def create_plugin(host,parent): return object()\n', encoding='utf-8')
    root = Path(__file__).resolve().parents[1]
    script = ('import sys\nfrom pathlib import Path\nfrom plugin_host import discover_plugins, load_plugin\n'
              'spec=discover_plugins(Path(sys.argv[1]))[0][0]\nload_plugin(spec,None,None)\n'
              'print("ready",flush=True)\nsys.stdin.readline()\n')
    process = subprocess.Popen([sys.executable, '-u', '-c', script, str(plugins)],
        cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline().strip() == 'ready'
        with pytest.raises(PluginLockBusy):
            PluginLifecycleLock(plugins, 'example', exclusive=True)
    finally:
        process.communicate('\n', timeout=15)
    assert process.returncode == 0
    with PluginLifecycleLock(plugins, 'example', exclusive=True):
        pass
