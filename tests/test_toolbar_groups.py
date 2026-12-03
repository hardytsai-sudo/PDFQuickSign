import tkinter as tk
from pathlib import Path

import pymupdf
import pytest

from quick_sign import QuickSign, THEME_PALETTES, _parse_startup_args
from pdf_editor_gui import PdfEditorWindow


@pytest.fixture(scope='module')
def root():
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


def test_main_toolbar_and_settings_groups(root):
    app = QuickSign(root, dnd_available=False)
    try:
        assert set(app._toolbar_groups) == {'簽署', '預覽', '文件'}
        assert not hasattr(app, '_settings_button')
        assert '外掛' in app.settings_group.cget('values')
        assert app._quick_sign_button.cget('text') == '數位簽章'
        assert app._quick_sign_button.cget('style') == 'PDFQuickSign.Icon.TButton'
        assert app._previous_page_button.cget('text') == '上一頁'
        assert app._next_page_button.cget('text') == '下一頁'
        assert app._advanced_toolbar_buttons[0].master is app._toolbar_groups['預覽']
        assert set(app._toolbar_group_buttons) == {'簽署', '預覽', '文件', 'PDF 編輯'}
        assert app._quick_edit_button.master is app._toolbar_tab_strip
        assert [button.cget('text') for button in (
            app._sign_tool_button, app._stamp_tool_button,
            app._check_tool_button, app._cross_tool_button,
            app._select_tool_button)] == [
                '簽名', '蓋章', '打勾', '打叉', '選取']
        app._toolbar_group_buttons['簽署'].invoke()
        assert app._toolbar_groups['簽署'].winfo_manager() == 'pack'
        app._sign_tool_button.invoke()
        assert app._placement_armed and app.stamp_kind.get() == 'image'
        app._check_tool_button.invoke()
        check_stamp = {'profile': app.profile_choice.get(),
                       'stamp_kind': app.stamp_kind.get(),
                       'stamp_color': app.stamp_color.get()}
        app._cross_tool_button.invoke()
        assert app.stamp_kind.get() == 'cross'
        assert app._stamp_profile(check_stamp)['stamp_kind'] == 'check'
        assert int(app._toolbar_groups['簽署'].cget('highlightthickness')) == 1
        palette = THEME_PALETTES[app.theme_choice.get()]
        assert app._toolbar_group_buttons['簽署'].cget('fg').lower() == '#ffffff'
        assert app._toolbar_group_buttons['簽署'].cget('bg').lower() == palette['accent'].lower()
        root.update_idletasks()
        tool_buttons = [app._sign_tool_button, app._stamp_tool_button,
                        app._check_tool_button, app._cross_tool_button,
                        app._select_tool_button]
        assert len({button.winfo_width() for button in tool_buttons}) == 1
        assert len({button.winfo_height() for button in tool_buttons}) == 1
        controls = [*tool_buttons, app.profile_combo,
                    app._plugin_group_more_buttons['簽署']]
        y_positions = [widget.winfo_rooty() for widget in controls]
        assert max(y_positions) - min(y_positions) <= 1
        assert max(widget.winfo_height() for widget in controls) - min(
            widget.winfo_height() for widget in controls) <= 1
        def luminance(color):
            values = [int(color[index:index+2], 16) / 255 for index in (1, 3, 5)]
            channels = [value / 12.92 if value <= .04045
                        else ((value + .055) / 1.055) ** 2.4 for value in values]
            return .2126 * channels[0] + .7152 * channels[1] + .0722 * channels[2]
        for theme, colors in THEME_PALETTES.items():
            app.theme_choice.set(theme)
            app._switch_theme(persist=False)
            foreground = app._toolbar_group_buttons['預覽'].cget('fg')
            background = app._toolbar_group_buttons['預覽'].cget('bg')
            high, low = sorted((luminance(foreground), luminance(background)), reverse=True)
            assert (high + .05) / (low + .05) >= 3
        app._toolbar_group_buttons['預覽'].invoke()
        assert not app._toolbar_groups['簽署'].winfo_manager()
        assert app._toolbar_groups['預覽'].winfo_manager() == 'pack'
        app._toolbar_group_buttons['預覽'].invoke()
        assert app._toolbar_groups['預覽'].winfo_manager() == 'pack'
        app.show_settings('AI API')
        assert app.settings_group.get() == '連線與整合'
        assert app.settings_tabs.select() == str(app._settings_tab_hosts['AI API'])
        visible = [tab for tab in app.settings_tabs.tabs()
                   if app.settings_tabs.tab(tab, 'state') != 'hidden']
        assert len(visible) == 2
        app.show_settings('簽名')
        assert app.settings_tabs.select() == str(app._settings_tab_hosts['簽名'])
    finally:
        if app._document_workspace:
            app._document_workspace.close()
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()


def test_no_plugins_startup_parameter_and_host_mode(root, monkeypatch):
    args, unknown = _parse_startup_args(['--no-plugins'])
    assert args.no_plugins and not unknown
    monkeypatch.setattr('plugin_host.discover_plugins',
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(
                            AssertionError('外掛不應被掃描')))
    app = QuickSign(root, dnd_available=False, load_plugins=False)
    try:
        assert not app.plugins_enabled
        assert not app._declared_toolbar_buttons
        app._refresh_plugin_settings()
        labels = [str(widget.cget('text'))
                  for widget in app._plugin_settings_list.winfo_children()
                  if widget.winfo_class() in ('TLabel', 'Label')]
        assert any('--no-plugins' in label for label in labels)
    finally:
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()


def test_settings_shows_and_opens_log_folder(tmp_path, root, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    opened = []
    monkeypatch.setattr('quick_sign.os.startfile', lambda path: opened.append(path))
    app = QuickSign(root, dnd_available=False)
    try:
        expected = tmp_path / 'local' / 'PDFQuickSign'
        app.show_settings('外觀')
        assert Path(app.diagnostic_log_path.get()) == expected / 'startup.log'
        app.open_log_folder()
        assert expected.is_dir()
        assert opened == [str(expected)]
    finally:
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()


def test_editor_toolbar_groups(tmp_path, root):
    source = tmp_path / 'sample.pdf'
    with pymupdf.open() as doc:
        doc.new_page()
        doc.save(source)
    editor = PdfEditorWindow(root, str(source))
    try:
        editor._editor_group_buttons['常用'].invoke()
        assert editor._editor_groups['常用'].winfo_manager() == 'pack'
        editor._editor_group_buttons['頁面'].invoke()
        assert not editor._editor_groups['常用'].winfo_manager()
        assert editor._editor_groups['頁面'].winfo_manager() == 'pack'
        editor._editor_group_buttons['頁面'].invoke()
        assert not editor._editor_groups['頁面'].winfo_manager()
        assert editor._editor_save_button.cget('text') == '套用編輯'
        assert not hasattr(editor, '_typed_signature_button')
    finally:
        editor.session.close()
        editor.win.destroy()


def test_editor_common_buttons_visible_and_insert_image(tmp_path, root, monkeypatch):
    from types import SimpleNamespace
    from PIL import Image
    source=tmp_path/'sample.pdf'; image=tmp_path/'image.png'
    with pymupdf.open() as doc:
        doc.new_page(); doc.save(source)
    Image.new('RGB',(30,20),'red').save(image)
    editor=PdfEditorWindow(root,str(source))
    try:
        root.update_idletasks()
        assert editor._active_editor_group is None
        for mode in ('select','text','image'):
            button=editor._mode_buttons[mode]
            assert button.master is editor._editor_commandbar and button.winfo_manager() == 'pack'
        editor._mode_buttons['image'].invoke()
        assert editor.mode == 'image'
        monkeypatch.setattr('pdf_editor_gui.filedialog.askopenfilename',lambda **kw:str(image))
        monkeypatch.setattr(editor,'_coord',lambda _event:(50,50))
        event=SimpleNamespace(x=50,y=50,state=0)
        editor.on_canvas_press(event);editor.on_canvas_release(event)
        assert editor.session.doc[0].get_images() and editor.mode == 'select'
    finally:
        editor.session.close();editor.win.destroy()


def test_embedded_editor_shows_image_button_immediately(tmp_path, root, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path/'local'))
    source=tmp_path/'sample.pdf'
    with pymupdf.open() as doc:
        for page_no in range(3):
            page = doc.new_page()
            page.insert_text((40, 60), f'page {page_no + 1}')
        doc.save(source)
    app=QuickSign(root,dnd_available=False)
    try:
        assert app.add_file(str(source));app.on_tab()
        app.files[str(source)]['page'] = 2
        app.fit = False
        app.zoom = 1.35
        app.render()
        original_tab = app.tabs.select()
        app._toolbar_group_buttons['PDF 編輯'].invoke()
        editor=app._pdf_editor;assert editor is not None
        root.update_idletasks()
        assert app.tabs.select() == original_tab
        assert editor.shared_canvas is app.canvas
        assert editor.page_index == 2
        assert editor.fit is False and editor.scale == 1.35
        assert app._active_toolbar_group == 'PDF 編輯'
        assert app._toolbar_tab_strip.winfo_manager() == 'pack'
        assert not app._toolbar_command_row.winfo_manager()
        assert app._toolbar_group_buttons['PDF 編輯'].cget('bg').lower() == \
               THEME_PALETTES[app.theme_choice.get()]['accent'].lower()
        assert int(app._main_toolbar.cget('height')) >= editor._editor_toolbar_canvas.winfo_reqheight() + 4
        assert editor._mode_buttons['image'].master is editor._editor_commandbar
        assert editor._mode_buttons['image'].winfo_manager()=='pack'
        assert editor._editor_toolbar_canvas.xview()[0]==0
        editor._mode_buttons['image'].invoke();assert editor.mode=='image'
        editor._close_editor()
        assert app._toolbar_command_row.winfo_manager() == 'pack'
        assert app.tabs.select() == original_tab
        assert int(app._main_toolbar.cget('height')) == app._toolbar_metrics()['ribbon_height'] + 4
    finally:
        if app._pdf_editor is not None: app._pdf_editor._close_editor()
        for item in app.files.values():item['doc'].close()
        app.attachment_cache.cleanup();app.editor_cache.cleanup()
