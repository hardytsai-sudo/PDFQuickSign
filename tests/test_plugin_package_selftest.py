import os
from pathlib import Path
import subprocess
import sys


def test_plugin_selftest_isolated_and_failure_reported(tmp_path):
    project = Path(__file__).resolve().parents[1]
    user = tmp_path / 'existing-user'; user.mkdir()
    marker = user / 'keep.txt'; marker.write_text('preserve', encoding='utf-8')
    env = dict(os.environ, LOCALAPPDATA=str(user), APPDATA=str(user))
    check = ('import os,launcher\n'
             'before=(os.environ["LOCALAPPDATA"],os.environ["APPDATA"])\n'
             'code=launcher._plugin_self_test()\n'
             'assert (os.environ["LOCALAPPDATA"],os.environ["APPDATA"])==before\n'
             'raise SystemExit(code)\n')
    result = subprocess.run([sys.executable,'-c',check], cwd=project, env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert marker.read_text(encoding='utf-8') == 'preserve'
    assert list(user.iterdir()) == [marker]
    failure = ('import launcher,plugin_services\n'
               'def broken(*a,**k): raise RuntimeError("injected failure")\n'
               'plugin_services.PluginServices.open_pdf_bytes_result=broken\n'
               'raise SystemExit(launcher._plugin_self_test())\n')
    result = subprocess.run([sys.executable,'-c',failure], cwd=project, env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 2
    assert marker.read_text(encoding='utf-8') == 'preserve'
    multi_failure = ('import launcher,plugin_services\n'
                     'def broken(*a,**k): raise RuntimeError("injected multi-source failure")\n'
                     'plugin_services.PluginServices.open_pdf_bytes_result_for_sources=broken\n'
                     'raise SystemExit(launcher._plugin_self_test())\n')
    result = subprocess.run([sys.executable,'-c',multi_failure], cwd=project, env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 2 and marker.read_text(encoding='utf-8') == 'preserve'
    from plugin_host import discover_plugins
    specs, _ = discover_plugins(project / 'plugins')
    mermaid_spec = next((spec for spec in specs if spec.id == 'mermaid-studio'), None)
    if mermaid_spec:
        mermaid = mermaid_spec.entry
        original = mermaid.read_bytes()
        result = subprocess.run([sys.executable,'-c',
            'import launcher; raise SystemExit(launcher._plugin_self_test(include_mermaid=True))'],
            cwd=project, env=env, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr
        assert mermaid.read_bytes() == original and marker.read_text(encoding='utf-8') == 'preserve'
