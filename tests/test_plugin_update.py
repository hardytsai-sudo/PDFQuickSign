import json
import zipfile
from pathlib import Path

import pytest

import plugin_host
from plugin_host import PluginError, update_plugin, rollback_plugin, remove_plugin, install_plugin, schedule_plugin_removal, process_pending_plugin_removals
from plugin_lifecycle import PluginLifecycleLock, PluginLockBusy


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))


def package(path, version, plugin_id='demo'):
    path.mkdir(parents=True)
    (path / 'plugin.json').write_text(json.dumps({'id':plugin_id, 'name':'Demo',
        'version':version, 'api_version':1, 'entry':'plugin.py'}), encoding='utf-8')
    (path / 'plugin.py').write_text('VALUE = ' + repr(version), encoding='utf-8')
    return path


def test_update_and_rollback_preserve_both_versions(tmp_path):
    root = tmp_path / 'installed'; current = package(root / 'custom-folder', '1')
    (current / 'local-data').write_text('keep', encoding='utf-8')
    source = package(tmp_path / 'source', '2')
    result = update_plugin(source, root)
    assert (current / 'plugin.py').read_text() == "VALUE = '2'"
    assert (result['backup'] / 'local-data').read_text() == 'keep'
    assert result['old_version'] == '1' and result['new_version'] == '2'
    restored = rollback_plugin(root, 'demo', result['backup'].parent)
    assert (current / 'local-data').read_text() == 'keep'
    assert (restored['backup'] / 'plugin.py').read_text() == "VALUE = '2'"
    assert restored['new_version'] == '1'


def test_remove_preserves_files_and_can_reinstall(tmp_path):
    root = tmp_path / 'installed'; current = package(root / 'custom-folder', '1')
    (current / 'local-data').write_text('keep', encoding='utf-8')
    reviewed = []
    assert remove_plugin(root, 'demo', lambda info: reviewed.append(info) or False) is None
    assert reviewed[0]['version'] == '1' and current.exists()
    result = remove_plugin(root, 'demo', lambda info: True)
    assert not current.exists() and (result['backup'] / 'local-data').read_text() == 'keep'
    restored = install_plugin(result['backup'], root)
    assert (restored / 'local-data').read_text() == 'keep'


def test_remove_refuses_busy_but_allows_optional_provider(tmp_path):
    root = tmp_path / 'installed'; current = package(root / 'demo', '1')
    with PluginLifecycleLock(root, 'demo'):
        with pytest.raises(PluginLockBusy): remove_plugin(root, 'demo')
    assert current.exists()
    core = package(root / 'ocr-provider', '1', 'ocr-provider')
    result = remove_plugin(root, 'ocr-provider')
    assert not core.exists() and result['backup'].is_dir()


def test_remove_unrelated_plugin_when_another_id_is_duplicated(tmp_path):
    root = tmp_path / 'installed'; current = package(root / 'demo', '1')
    package(root / 'copy-a', '1', 'other')
    package(root / 'copy-b', '1', 'other')
    result = remove_plugin(root, 'demo')
    assert not current.exists() and result['backup'].is_dir()
    with pytest.raises(PluginError, match='重複'):
        remove_plugin(root, 'other')


def test_scheduled_remove_waits_for_lock_and_rejects_changed_entry(tmp_path):
    root = tmp_path / 'installed'; current = package(root / 'demo', '1')
    schedule_plugin_removal(root, 'demo')
    with PluginLifecycleLock(root, 'demo'):
        removed, errors = process_pending_plugin_removals(root)
        assert not removed and errors and current.exists()
    (current / 'plugin.py').write_text('changed', encoding='utf-8')
    removed, errors = process_pending_plugin_removals(root)
    assert not removed and errors and current.exists()
    (current / 'plugin.py').write_text("VALUE = '1'", encoding='utf-8')
    removed, errors = process_pending_plugin_removals(root)
    assert not errors and len(removed) == 1 and not current.exists()
    assert (removed[0]['backup'] / 'plugin.py').read_text() == "VALUE = '1'"


def test_update_from_zip(tmp_path):
    root = tmp_path / 'installed'; current = package(root / 'demo', '1')
    archive = tmp_path / 'update.zip'
    with zipfile.ZipFile(archive, 'w') as output:
        output.writestr('package/plugin.json', json.dumps({'id':'demo', 'name':'Demo',
            'version':'2', 'api_version':1, 'entry':'plugin.py'}))
        output.writestr('package/plugin.py', "VALUE = '2'")
    result = update_plugin(archive, root)
    assert result['new_version'] == '2'
    assert (current / 'plugin.py').read_text() == "VALUE = '2'"


def test_update_review_cancel_and_staged_content(tmp_path):
    root = tmp_path / 'installed'; current = package(root / 'demo', '1')
    source = package(tmp_path / 'source', '2')
    manifest_path = source / 'plugin.json'
    manifest = json.loads(manifest_path.read_text())
    manifest['requires_modules'] = ['pdfqs_test_definitely_missing_module']
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    captured = []
    assert update_plugin(source, root, confirm=lambda info: captured.append(info) or False) is None
    assert captured[0]['old_version'] == '1' and captured[0]['new_version'] == '2'
    assert captured[0]['missing_modules'] == ('pdfqs_test_definitely_missing_module',)
    assert (current / 'plugin.py').read_text() == "VALUE = '1'"
    assert not (root / '.plugin-backups').exists()
    def confirm(info):
        (source / 'plugin.py').write_text("VALUE = 'changed after review'", encoding='utf-8')
        return True
    result = update_plugin(source, root, confirm=confirm)
    assert result['new_version'] == '2'
    assert (current / 'plugin.py').read_text() == "VALUE = '2'"


def test_update_rejects_busy_and_invalid_without_changing_old_plugin(tmp_path):
    root = tmp_path / 'installed'; current = package(root / 'demo', '1')
    source = package(tmp_path / 'source', '2')
    with PluginLifecycleLock(root, 'demo'):
        with pytest.raises(PluginLockBusy): update_plugin(source, root)
    assert (current / 'plugin.py').read_text() == "VALUE = '1'"
    (source / 'plugin.json').write_text('{}', encoding='utf-8')
    with pytest.raises(PluginError): update_plugin(source, root)
    assert (current / 'plugin.py').read_text() == "VALUE = '1'"


def test_failed_swap_restores_original(tmp_path, monkeypatch):
    root = tmp_path / 'installed'; current = package(root / 'demo', '1')
    source = package(tmp_path / 'source', '2')
    original_rename = plugin_host.os.rename
    def fail_candidate(src, dst):
        if Path(dst) == current and '.update-' in str(src):
            raise OSError('simulated failure')
        return original_rename(src, dst)
    monkeypatch.setattr(plugin_host.os, 'rename', fail_candidate)
    with pytest.raises(OSError, match='simulated'): update_plugin(source, root)
    assert (current / 'plugin.py').read_text() == "VALUE = '1'"


def test_failed_restore_keeps_old_version_in_backup(tmp_path, monkeypatch):
    root = tmp_path / 'installed'; current = package(root / 'demo', '1')
    source = package(tmp_path / 'source', '2')
    original_rename = plugin_host.os.rename
    def fail_restore(src, dst):
        if Path(dst) == current:
            raise OSError('simulated restore failure')
        return original_rename(src, dst)
    monkeypatch.setattr(plugin_host.os, 'rename', fail_restore)
    with pytest.raises(PluginError, match='原版保留'):
        update_plugin(source, root)
    backups = list((root / '.plugin-backups' / 'demo').glob('*/plugin/plugin.py'))
    assert len(backups) == 1 and backups[0].read_text() == "VALUE = '1'"


def test_rejects_unrelated_backup_and_updates_optional_provider(tmp_path):
    root = tmp_path / 'installed'; package(root / 'demo', '1')
    other = package(tmp_path / 'elsewhere' / 'plugin', '0')
    with pytest.raises(PluginError, match='備份資料夾'):
        rollback_plugin(root, 'demo', other.parent)
    package(root / 'ocr-provider', '1', 'ocr-provider')
    new = package(tmp_path / 'source', '2', 'ocr-provider')
    result = update_plugin(new, root)
    assert result['new_version'] == '2'


def test_update_rejects_incompatible_settings_without_disclosing_values(tmp_path):
    root = tmp_path / 'installed'; current = package(root / 'demo', '1')
    source = package(tmp_path / 'source', '2')
    manifest = json.loads((source / 'plugin.json').read_text())
    manifest['settings'] = [{'key':'mode','label':'模式','type':'choice',
                             'default':'new','options':['new']}]
    (source / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    settings = tmp_path / 'local' / 'PDFQuickSign' / 'plugin_settings' / 'demo.json'
    settings.parent.mkdir(parents=True); settings.write_text('{"mode":"sensitive-old"}', encoding='utf-8')
    before = settings.read_bytes()
    with pytest.raises(PluginError, match='不相容') as error:
        update_plugin(source, root)
    assert 'sensitive-old' not in str(error.value)
    assert settings.read_bytes() == before
    assert (current / 'plugin.py').read_text() == "VALUE = '1'"
    assert not (root / '.plugin-backups').exists()


def test_rollback_checks_current_settings_against_old_schema(tmp_path):
    root = tmp_path / 'installed'; current = package(root / 'demo', '1')
    old = json.loads((current / 'plugin.json').read_text())
    old['settings'] = [{'key':'mode','label':'模式','type':'choice',
                        'default':'old','options':['old']}]
    (current / 'plugin.json').write_text(json.dumps(old), encoding='utf-8')
    source = package(tmp_path / 'source', '2')
    settings = tmp_path / 'local' / 'PDFQuickSign' / 'plugin_settings' / 'demo.json'
    settings.parent.mkdir(parents=True); settings.write_text('{"mode":"old"}', encoding='utf-8')
    result = update_plugin(source, root)
    settings.write_text('{"mode":"new"}', encoding='utf-8')
    with pytest.raises(PluginError, match='不相容'):
        rollback_plugin(root, 'demo', result['backup'].parent)
    assert (current / 'plugin.py').read_text() == "VALUE = '2'"
    assert result['backup'].is_dir() and json.loads(settings.read_text())['mode'] == 'new'


def test_rejects_plaintext_to_secret_conversion(tmp_path):
    root = tmp_path / 'installed'; current = package(root / 'demo', '1')
    source = package(tmp_path / 'source', '2')
    manifest = json.loads((source / 'plugin.json').read_text())
    manifest['settings'] = [{'key':'password','label':'密碼','type':'secret'}]
    (source / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    settings = tmp_path / 'local' / 'PDFQuickSign' / 'plugin_settings' / 'demo.json'
    settings.parent.mkdir(parents=True); settings.write_text('{"password":"secret-value"}', encoding='utf-8')
    with pytest.raises(PluginError, match='一般設定檔') as error:
        update_plugin(source, root)
    assert 'secret-value' not in str(error.value)
    assert (current / 'plugin.py').read_text() == "VALUE = '1'"
