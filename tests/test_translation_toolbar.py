import tkinter as tk
import pymupdf

from quick_sign import QuickSign


def test_translation_is_plugin_only_but_host_can_create_progress_tab(tmp_path):
    root = tk.Tk()
    root.withdraw()
    app = QuickSign(root, dnd_available=False)
    try:
        assert '翻譯' not in app._toolbar_groups
        assert not hasattr(app, '_translation_toolbar_menu')
        source = tmp_path / 'source.pdf'
        doc = pymupdf.open()
        doc.new_page()
        doc.save(source)
        doc.close()
        assert app.add_file(str(source))
        original_tab = str(app.files[str(source)]['tab'])
        app._workspace_async = lambda *_: None
        app._translate_current_to('英文')
        assert original_tab in app.tabs.tabs()
        assert app._translation_progress_tab in app.tabs.tabs()
        assert '正在翻譯' in app._translation_progress_text.get()
    finally:
        for item in app.files.values(): item['doc'].close()
        if app._document_workspace: app._document_workspace.close()
        root.destroy()
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()


def test_plugin_translation_offers_choices_for_current_document(tmp_path, monkeypatch):
    root = tk.Tk()
    root.withdraw()
    app = QuickSign(root, dnd_available=False)
    try:
        source = tmp_path / 'source.pdf'
        doc = pymupdf.open()
        doc.new_page()
        doc.save(source)
        doc.close()
        assert app.add_file(str(source))
        choices = []
        invoked = []
        class Menu:
            def __init__(self, *args, **kwargs): pass
            def add_command(self, **kwargs): choices.append(kwargs)
            def tk_popup(self, x, y): choices[1]['command']()
            def grab_release(self): pass
        app._translate_workspace_document = lambda: invoked.append(app._translation_target.get())
        monkeypatch.setattr(tk, 'Menu', Menu)
        from plugin_services import PluginServices
        PluginServices(app, 'translation-provider').invoke_tool('translate')
        assert len(choices) == 5
        assert invoked == ['英文']
    finally:
        for item in app.files.values(): item['doc'].close()
        if app._document_workspace: app._document_workspace.close()
        root.destroy()
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()
