import json
import tkinter as tk

from quick_sign import QuickSign


def write_package(path, version):
    path.mkdir(parents=True)
    (path / 'plugin.json').write_text(json.dumps({'id':'demo','name':'Demo',
        'version':version,'api_version':1,'entry':'plugin.py'}), encoding='utf-8')
    (path / 'plugin.py').write_text('def create_plugin(host,parent): return object()\n', encoding='utf-8')


def test_remove_plugin_through_settings(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'; write_package(plugins / 'demo', '1')
    messages, questions, errors = [], [], []
    monkeypatch.setattr('quick_sign.messagebox.askyesno', lambda *a, **k: questions.append(a) or True)
    monkeypatch.setattr('quick_sign.messagebox.showinfo', lambda *a, **k: messages.append(a))
    monkeypatch.setattr('quick_sign.messagebox.showerror', lambda *a, **k: errors.append(a))
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        app._refresh_plugin_settings()
        header, body = app._plugin_cards['demo']; header.invoke()
        buttons = [w for w in body.winfo_children()
                   if w.winfo_class() == 'TButton' and w.cget('text') == '移除並保留備份']
        assert len(buttons) == 1
        buttons[0].invoke()
        assert questions and messages and not errors and not (plugins / 'demo').exists()
        assert list((plugins / '.plugin-backups' / 'demo').glob('*/plugin/plugin.json'))
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_loaded_plugin_can_schedule_removal_for_next_start(tmp_path, monkeypatch):
    import os
    import plugin_lifecycle
    from plugin_host import discover_plugins, process_pending_plugin_removals
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'; write_package(plugins / 'demo', '1')
    notices=[]; errors=[]
    monkeypatch.setattr('quick_sign.messagebox.askyesno', lambda *a, **k:True)
    monkeypatch.setattr('quick_sign.messagebox.showinfo', lambda *a, **k:notices.append(a))
    monkeypatch.setattr('quick_sign.messagebox.showerror', lambda *a, **k:errors.append(a))
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda:plugins)
        app._open_plugin(discover_plugins(plugins)[0][0])
        tab=next(iter(app._plugin_tabs)); assert app._close_plugin(tab)
        app._remove_plugin_dialog('demo')
        assert notices and not errors and (plugins/'demo').exists()
    finally:
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
    key=(os.path.normcase(str(plugins.resolve())), 'demo')
    with plugin_lifecycle._guard:
        lock=plugin_lifecycle._runtime_locks.pop(key)
    lock.close()
    removed, errors=process_pending_plugin_removals(plugins)
    assert not errors and len(removed)==1 and not (plugins/'demo').exists()
    assert (removed[0]['backup']/'plugin.json').is_file()


def test_next_start_executes_scheduled_removal(tmp_path, monkeypatch):
    from plugin_host import schedule_plugin_removal
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins=tmp_path/'plugins'; write_package(plugins/'demo', '1')
    schedule_plugin_removal(plugins, 'demo')
    monkeypatch.setattr(QuickSign, '_plugin_root', lambda self:plugins)
    notices=[]
    monkeypatch.setattr('quick_sign.messagebox.showwarning', lambda *a, **k:notices.append(a))
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        root.update_idletasks()
        assert not (plugins/'demo').exists()
        assert list((plugins/'.plugin-backups'/'demo').glob('*/plugin/plugin.json'))
        assert notices and 'demo' in notices[0][1]
    finally:
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()


def test_update_and_rollback_through_gui(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'; write_package(plugins / 'demo', '1')
    source = tmp_path / 'source'; write_package(source, '2')
    choices = [str(source)]
    messages = []; errors = []; questions = []
    monkeypatch.setattr('quick_sign.filedialog.askdirectory', lambda **kw: choices.pop(0))
    monkeypatch.setattr('quick_sign.messagebox.askyesno', lambda *a, **k: questions.append(a) or True)
    monkeypatch.setattr('quick_sign.messagebox.showinfo', lambda *a, **k: messages.append(a))
    monkeypatch.setattr('quick_sign.messagebox.showerror', lambda *a, **k: errors.append(a))
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        app._update_plugin_dialog('folder')
        assert not errors and messages
        assert 'demo' in questions[0][1] and '1 → 2' in questions[0][1]
        assert json.loads((plugins / 'demo' / 'plugin.json').read_text())['version'] == '2'
        backup = next((plugins / '.plugin-backups' / 'demo').iterdir())
        choices.append(str(backup))
        app._rollback_plugin_dialog()
        assert not errors and len(messages) == 2
        assert json.loads((plugins / 'demo' / 'plugin.json').read_text())['version'] == '1'
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_startup_recovers_interrupted_update_and_notifies(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'
    record = plugins / '.plugin-backups' / 'demo' / ('a' * 32)
    write_package(record / 'plugin', '1')
    (record / 'recovery.json').write_text(json.dumps({
        'format':1, 'id':'demo', 'destination':'custom'}), encoding='utf-8')
    warnings = []
    monkeypatch.setattr('quick_sign.messagebox.showwarning', lambda *a, **k: warnings.append(a))
    monkeypatch.setattr(QuickSign, '_plugin_root', lambda self: plugins)
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        root.update_idletasks()
        assert (plugins / 'custom' / 'plugin.json').is_file()
        assert warnings and 'demo' in warnings[0][1]
        assert not (record / 'recovery.json').exists()
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_update_refuses_unsaved_plugin_settings(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    warnings = []
    monkeypatch.setattr('quick_sign.messagebox.showwarning', lambda *a, **k: warnings.append(a))
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        app._plugin_settings_drafts['demo'] = {'pending': True}
        app._update_plugin_dialog('folder')
        app._rollback_plugin_dialog()
        assert len(warnings) == 2 and app._plugin_settings_drafts['demo']
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_install_review_cancel_from_gui(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins = tmp_path / 'plugins'; source = tmp_path / 'source'
    write_package(source, '2')
    questions = []
    monkeypatch.setattr('quick_sign.filedialog.askdirectory', lambda **kw: str(source))
    monkeypatch.setattr('quick_sign.messagebox.askyesno', lambda *a, **k: questions.append(a) or False)
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        app._install_plugin_dialog('folder')
        assert len(questions) == 1 and 'demo' in questions[0][1] and '2' in questions[0][1]
        assert not (plugins / 'demo').exists()
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()
