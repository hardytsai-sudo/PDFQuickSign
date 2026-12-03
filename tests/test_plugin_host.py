import json
from pathlib import Path

import pytest

from plugin_host import (PluginError, discover_plugins, load_plugin, install_plugin,
                         plugin_entry_diagnostics, verify_plugin_runtime)


def write_plugin(root, name, manifest, code='def create_plugin(host, parent):\n    return object()\n'):
    folder = root / name
    folder.mkdir()
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(code, encoding='utf-8')
    return folder


def manifest(pid='demo'):
    return {'id': pid, 'name': 'Demo', 'version': '1.0', 'api_version': 1, 'entry': 'plugin.py'}


def test_discovery_does_not_execute_and_user_action_loads(tmp_path):
    marker = tmp_path / 'executed'
    write_plugin(tmp_path, 'demo', manifest(), f"from pathlib import Path\nPath({str(marker)!r}).touch()\ndef create_plugin(host, parent):\n    return object()\n")
    specs, errors = discover_plugins(tmp_path)
    assert not errors and len(specs) == 1 and not marker.exists()
    assert load_plugin(specs[0], object(), object()) is not None
    assert marker.exists()


def test_plugin_relative_imports_do_not_collide(tmp_path):
    for name in ('one', 'two', 'a-b', 'a_b'):
        folder = write_plugin(tmp_path, name, manifest(name),
            'from .plugin.core import VALUE\ndef create_plugin(host,parent): return VALUE\n')
        package = folder / 'plugin'; package.mkdir()
        (package / '__init__.py').write_text('', encoding='utf-8')
        (package / 'core.py').write_text(f'VALUE = {name!r}\n', encoding='utf-8')
    specs, errors = discover_plugins(tmp_path)
    assert not errors
    assert {spec.id: load_plugin(spec, None, None) for spec in specs} == {
        'one':'one', 'two':'two', 'a-b':'a-b', 'a_b':'a_b'}


def test_entry_import_diagnostics_do_not_execute_plugin(tmp_path):
    marker = tmp_path / 'executed'
    folder = write_plugin(tmp_path, 'demo', manifest(),
        f'from pathlib import Path\nPath({str(marker)!r}).touch()\nfrom plugin.core import value\n')
    (folder / 'plugin').mkdir()
    spec = discover_plugins(tmp_path)[0][0]
    warnings = plugin_entry_diagnostics(spec)
    assert len(warnings) == 1 and 'plugin' in warnings[0] and '相對匯入' in warnings[0]
    assert not marker.exists()
    seen = []
    assert install_plugin(folder, tmp_path / 'installed', confirm=lambda info: seen.append(info) or False) is None
    assert seen[0]['diagnostics'] == warnings and not marker.exists()
    (folder / 'plugin.py').write_text('from .plugin.core import value\n', encoding='utf-8')
    assert plugin_entry_diagnostics(spec) == ()
    (folder / 'plugin.py').write_text('def broken(:\n', encoding='utf-8')
    assert '語法' in plugin_entry_diagnostics(spec)[0]


def test_failed_plugin_import_removes_submodules_before_retry(tmp_path):
    folder = write_plugin(tmp_path, 'retry', manifest('retry'),
        'from .plugin.core import VALUE\nraise RuntimeError("broken")\n')
    package=folder/'plugin';package.mkdir()
    (package/'__init__.py').write_text('',encoding='utf-8')
    core=package/'core.py';core.write_text('VALUE = "old"\n',encoding='utf-8')
    spec=discover_plugins(tmp_path)[0][0]
    with pytest.raises(PluginError,match='broken'):load_plugin(spec,None,None)
    core.write_text('VALUE = "corrected value"\n',encoding='utf-8')
    (folder/'plugin.py').write_text('from .plugin.core import VALUE\ndef create_plugin(host,parent): return VALUE\n',encoding='utf-8')
    assert load_plugin(spec,None,None)=='corrected value'


def test_invalid_entries_and_versions_are_rejected(tmp_path):
    write_plugin(tmp_path, 'badver', {**manifest('badver'), 'api_version': 2})
    write_plugin(tmp_path, 'escape', {**manifest('escape'), 'entry': '../outside.py'})
    specs, errors = discover_plugins(tmp_path)
    assert not specs and len(errors) == 2


def test_corrupt_and_unreadable_plugins_do_not_block_healthy_plugins(tmp_path, monkeypatch):
    write_plugin(tmp_path, 'healthy', manifest('healthy'))
    bad = tmp_path / 'deep'; bad.mkdir()
    (bad / 'plugin.json').write_text('{"extra":' + '[' * 2000 + '0' + ']' * 2000 + '}', encoding='utf-8')
    inaccessible = tmp_path / 'inaccessible'; inaccessible.mkdir()
    is_dir = Path.is_dir
    def simulated_permission_error(path):
        if path == inaccessible: raise PermissionError('unreadable plugin folder')
        return is_dir(path)
    monkeypatch.setattr(Path, 'is_dir', simulated_permission_error)
    specs, errors = discover_plugins(tmp_path)
    assert [spec.id for spec in specs] == ['healthy']
    assert any('deep:' in error for error in errors)
    assert any('inaccessible:' in error for error in errors)


@pytest.mark.parametrize('selection,requires,surfaces', [
    ('yes', 'pdf', ['context']), (True, 'office', ['context']),
    (True, 'pdf', ['menu']), (True, 'none', ['context'])])
def test_invalid_selection_command_declarations_are_rejected(tmp_path, selection, requires, surfaces):
    entry = {'id':'action','label':'Action','group':'document','requires':requires,
             'surfaces':surfaces,'requires_selection':selection}
    write_plugin(tmp_path, 'demo', {**manifest(), 'commands':[entry]})
    specs, errors = discover_plugins(tmp_path)
    assert not specs and errors and 'selection' in errors[0]


@pytest.mark.parametrize('services', [
    'workflow', [{'name':'bad name','provider':'provider'}],
    [{'name':'company.flow','provider':'BAD'}],
    [{'name':'company.flow','provider':'provider'}] * 2])
def test_invalid_service_requirements_are_rejected(tmp_path, services):
    entry = {'id':'action','label':'Action','group':'document','requires_services':services}
    write_plugin(tmp_path, 'demo', {**manifest(), 'commands':[entry]})
    specs, errors = discover_plugins(tmp_path)
    assert not specs and errors and 'service' in errors[0]


def test_required_capabilities_checked_without_executing_plugin(tmp_path):
    marker = tmp_path / 'executed'
    source = tmp_path / 'source'; source.mkdir()
    code = f"from pathlib import Path\nPath({str(marker)!r}).touch()\ndef create_plugin(host,parent): return object()\n"
    folder = write_plugin(source, 'future', {**manifest('future'),
        'requires_capabilities': ['document.pdf_original', 'bpm.submit']}, code)
    specs, errors = discover_plugins(source)
    assert not specs and len(errors) == 1 and 'bpm.submit' in errors[0]
    with pytest.raises(PluginError, match='bpm.submit'):
        install_plugin(folder, tmp_path / 'installed')
    assert not marker.exists()
    (folder / 'plugin.json').write_text(json.dumps({**manifest('future'),
        'requires_capabilities': ['document.pdf_original', 'jobs']}), encoding='utf-8')
    # Capability names without a dot are valid existing host capabilities.
    specs, errors = discover_plugins(source)
    assert not errors and len(specs) == 1 and not marker.exists()
    assert install_plugin(folder, tmp_path / 'installed').name == 'future'


@pytest.mark.parametrize('value', ['jobs', ['jobs', 'jobs'], ['Bad capability'], [3], ['x' * 101]])
def test_invalid_required_capabilities_are_rejected(tmp_path, value):
    write_plugin(tmp_path, 'bad', {**manifest('bad'), 'requires_capabilities': value})
    specs, errors = discover_plugins(tmp_path)
    assert not specs and len(errors) == 1


def test_plugin_failure_is_reported(tmp_path):
    write_plugin(tmp_path, 'broken', manifest(), 'def create_plugin(host, parent):\n    raise ValueError("failure")\n')
    specs, _ = discover_plugins(tmp_path)
    with pytest.raises(PluginError, match='failure'):
        load_plugin(specs[0], None, None)


def test_install_folder_and_zip_without_executing(tmp_path):
    import zipfile
    source = tmp_path / 'source'; source.mkdir()
    marker = tmp_path / 'executed'
    folder = write_plugin(source, 'sample', manifest('sample'),
                          f"from pathlib import Path\nPath({str(marker)!r}).touch()\ndef create_plugin(host,parent): return object()\n")
    destination = install_plugin(folder, tmp_path / 'installed')
    assert destination.name == 'sample' and not marker.exists()
    assert len(discover_plugins(tmp_path / 'installed')[0]) == 1
    with pytest.raises(PluginError, match='已安裝'):
        install_plugin(folder, tmp_path / 'installed')
    archive = tmp_path / 'plugin.zip'
    with zipfile.ZipFile(archive, 'w') as z:
        z.writestr('package/plugin.json', json.dumps(manifest('zipdemo')))
        z.writestr('package/plugin.py', 'def create_plugin(host,parent): return object()')
    assert install_plugin(archive, tmp_path / 'installed').name == 'zipdemo'
    bad = tmp_path / 'bad.zip'
    with zipfile.ZipFile(bad, 'w') as z: z.writestr('../escape.txt', 'bad')
    with pytest.raises(PluginError, match='不安全'):
        install_plugin(bad, tmp_path / 'installed')
    assert not (tmp_path / 'escape.txt').exists()


def test_install_review_cancellation_does_not_install_or_execute(tmp_path):
    marker = tmp_path / 'executed'
    source = tmp_path / 'source'; source.mkdir()
    folder = write_plugin(source, 'demo', {**manifest(),
        'requires_modules':['pdfqs_test_definitely_missing_module']},
        f"from pathlib import Path\nPath({str(marker)!r}).touch()\ndef create_plugin(host,parent): return object()\n")
    seen = []
    result = install_plugin(folder, tmp_path / 'installed', confirm=lambda info: seen.append(info) or False)
    assert result is None and not marker.exists()
    assert seen[0]['id'] == 'demo' and seen[0]['version'] == '1.0'
    assert seen[0]['missing_modules'] == ('pdfqs_test_definitely_missing_module',)
    assert not (tmp_path / 'installed' / 'demo').exists()


def test_development_exe_uses_project_plugin_directory(tmp_path, monkeypatch):
    import sys
    from quick_sign import QuickSign
    project = tmp_path / 'project'
    output = project / 'Release_cxfreeze' / 'PDFQuickSign'
    output.mkdir(parents=True)
    (project / 'setup_cxfreeze.py').write_text('', encoding='utf-8')
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(output / 'PDFQuickSign.exe'))
    assert QuickSign._plugin_root(None) == project / 'plugins'


def test_example_opens_and_closes_in_main_workspace(tmp_path, monkeypatch):
    import tkinter as tk
    import shutil
    from quick_sign import QuickSign
    shutil.copytree(Path(__file__).resolve().parents[1] / 'plugins' / 'example', tmp_path / 'example')
    root = tk.Tk()
    root.withdraw()
    app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda:tmp_path)
        specs, errors = discover_plugins(tmp_path)
        assert not errors
        app._open_plugin(next(spec for spec in specs if spec.id == 'example'))
        root.update_idletasks()
        assert len(app._plugin_tabs) == 1
        tab = next(iter(app._plugin_tabs))
        app.on_tab()
        assert app._plugin_tabs[tab]['frame'].winfo_manager() == 'place'
        assert app._close_plugin(tab)
        assert not app._plugin_tabs
    finally:
        root.destroy()
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()
