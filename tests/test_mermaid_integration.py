import json
from pathlib import Path
import tkinter as tk

from quick_sign import QuickSign, THEME_PALETTES


def test_native_mermaid_opens_saves_and_reopens(tmp_path, monkeypatch):
    root = tk.Tk()
    root.withdraw()
    app = QuickSign(root, dnd_available=False)
    try:
        for theme in ('清爽藍', '薄荷綠', '經典藍灰'):
            app.theme_choice.set(theme)
            app._switch_theme(persist=False)
            button = app._toolbar_group_buttons['簽署']
            assert button.cget('background') == THEME_PALETTES[theme]['toolbar']
            button.invoke()
            assert button.cget('background') == THEME_PALETTES[theme]['selected']
            button.invoke()
            assert button.cget('background') == THEME_PALETTES[theme]['toolbar']
        assert app.open_document_tool('mermaid')
        root.update()
        tab = next(iter(app._plugin_tabs))
        state = app._plugin_tabs[tab]
        assert state['id'] == 'mermaid-studio'
        assert state['frame'].winfo_manager() == 'place'
        plugin = state['instance']
        assert len(plugin.graph.nodes) == 2
        events = []
        state['service'].subscribe('theme_changed', events.append)
        for theme in ('暖陽橘', '薄荷綠', '經典藍灰'):
            app.theme_choice.set(theme)
            app._switch_theme(persist=False)
            assert state['frame'].cget('background') == THEME_PALETTES[theme]['panel']
            assert events[-1] == state['service'].theme() == THEME_PALETTES[theme]
            assert plugin.canvas.cget('background') == 'white'
        plugin.graph.nodes[0].x = 222
        plugin.select_node(plugin.graph.nodes[0])
        plugin.property_label.set('核准')
        plugin.property_shape.set('菱形')
        plugin.property_fill.set('#88cc44')
        plugin.property_width.set('200')
        plugin.apply_properties()
        target = tmp_path / 'diagram.mmd'
        monkeypatch.setattr('tkinter.filedialog.asksaveasfilename', lambda **kwargs: str(target))
        app.on_tab()
        app._update_main_menus()
        assert app._main_menus[1].entrycget(2, 'state') == 'normal'
        assert app.save_current()
        assert 'flowchart' in target.read_text(encoding='utf-8')
        sidecar = json.loads(target.with_suffix('.studio.json').read_text(encoding='utf-8'))
        assert sidecar['layout']['nodes']['A']['x'] == 222
        assert sidecar['styles']['pdfqs_nodes']['A']['label'] == '核准'
        monkeypatch.setattr('tkinter.filedialog.askopenfilename', lambda **kwargs: str(target))
        plugin.graph.nodes[0].x = 111
        monkeypatch.setattr('tkinter.messagebox.askyesnocancel', lambda *a, **k: False)
        app._open_current_context()
        assert plugin.graph.node('A').x == 222
        assert plugin.graph.node('A').shape == 'diamond'
        assert plugin.graph.node('A').label == '核准'
        assert app._close_plugin(tab)
    finally:
        root.destroy()
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()
