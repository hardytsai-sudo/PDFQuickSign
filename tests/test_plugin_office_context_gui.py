import json
import tkinter as tk
import zipfile
from types import SimpleNamespace

from quick_sign import QuickSign


def test_office_panel_context_dispatches_only_matching_commands(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    source = tmp_path / 'source.docx'
    with zipfile.ZipFile(source, 'w') as archive:
        archive.writestr('[Content_Types].xml', '<Types/>')
        archive.writestr('_rels/.rels', '<Relationships/>')
        archive.writestr('word/document.xml', 'office sample')
    original = source.read_bytes()
    plugins = tmp_path / 'plugins'; folder = plugins / 'demo'; folder.mkdir(parents=True)
    marker = tmp_path / 'result.json'
    manifest = {'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
        'commands':[{'id':'office','label':'Office 命令','group':'document','requires':'office','surfaces':['context']},
                    {'id':'pdf','label':'PDF 命令','group':'document','requires':'pdf','surfaces':['context']}]}
    (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    (folder / 'plugin.py').write_text(
        'import json\nfrom pathlib import Path\nclass Plugin:\n'
        ' def __init__(self,host): self.host=host\n'
        f' def run_command(self,cmd):\n  result=self.host.read_original_office()\n  Path({str(marker)!r}).write_text(json.dumps({{"disk_only":result["disk_only"],"path":result["document"]["path"]}}),encoding="utf-8")\n'
        'def create_plugin(host,parent): return Plugin(host)\n', encoding='utf-8')
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    popup = []
    try:
        monkeypatch.setattr(app, '_plugin_root', lambda: plugins)
        monkeypatch.setattr(app, '_document_signature_status', lambda path:'unknown')
        assert app.add_office_file(str(source)); app.on_tab()
        def inspect(menu, x, y):
            index = next(i for i in range(menu.index('end') + 1)
                         if menu.type(i) == 'cascade' and menu.entrycget(i, 'label') == '外掛文件命令')
            child = root.nametowidget(menu.entrycget(index, 'menu'))
            popup.extend((child.entrycget(0,'state'), child.entrycget(1,'state')))
            child.invoke(0)
        monkeypatch.setattr(tk.Menu, 'tk_popup', inspect)
        assert app.on_office_context(SimpleNamespace(x_root=0,y_root=0)) == 'break'
        assert popup == ['normal','disabled']
        assert json.loads(marker.read_text(encoding='utf-8')) == {'disk_only':True, 'path':str(source)}
        assert source.read_bytes() == original
    finally:
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()
