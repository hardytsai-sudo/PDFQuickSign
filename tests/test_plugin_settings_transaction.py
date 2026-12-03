import os
import subprocess
import sys

from plugin_services import PluginServices


def test_concurrent_processes_merge_distinct_settings(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    code = (
        'import sys,time\nfrom plugin_services import PluginServices\n'
        's=PluginServices(None,"shared")\n'
        'for i in range(35):\n s.update_settings({sys.argv[1]:i})\n time.sleep(.001)\n'
    )
    processes = [subprocess.Popen([sys.executable, '-c', code, key],
                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=os.environ.copy())
                 for key in ('first', 'second')]
    for process in processes:
        out, err = process.communicate(timeout=30)
        assert process.returncode == 0, (out, err)
    assert PluginServices(None, 'shared').read_settings() == {'first':34, 'second':34}
