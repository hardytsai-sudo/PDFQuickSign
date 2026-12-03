import json
import tkinter as tk
from tkinter import ttk

import pymupdf

from quick_sign import QuickSign


def test_commands_follow_selected_document_type_and_recheck_on_execution(tmp_path, monkeypatch):
    plugin_root=tmp_path/'plugins';plugin_root.mkdir();folder=plugin_root/'demo';folder.mkdir()
    marker=tmp_path/'executed'
    data={'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py',
          'commands':[{'id':'pdf-only','label':'PDF','group':'document','requires':'pdf',
                       'surfaces':['menu','toolbar']},
                      {'id':'office-only','label':'Office','group':'document','requires':'office',
                       'surfaces':['menu','toolbar']}]}
    path=folder/'plugin.json';path.write_text(json.dumps(data),encoding='utf-8')
    (folder/'plugin.py').write_text(
        f'from pathlib import Path\nclass P:\n def __init__(self,host): self.host=host\n'
        f' def run_command(self,v): Path({str(marker)!r}).write_text(v+":"+self.host.current_document()["name"])\n'
        'def create_plugin(host,parent): return P(host)\n',encoding='utf-8')
    pdf=tmp_path/'one.pdf'
    with pymupdf.open() as doc:
        doc.new_page();doc.save(pdf)
    office=tmp_path/'one.docx';office.touch()
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:plugin_root)
        monkeypatch.setattr(app,'_document_signature_status',lambda _: 'unsigned')
        warnings=[];monkeypatch.setattr('quick_sign.messagebox.showwarning',lambda *a,**k:warnings.append(a))
        app._refresh_plugin_toolbar()
        pdf_button, office_button=app._declared_toolbar_buttons
        assert str(pdf_button.cget('state'))=='disabled'
        app._invoke_plugin_command('demo','pdf-only')
        assert warnings and not marker.exists()
        assert app.add_file(str(pdf));app.on_tab();root.update()
        assert str(pdf_button.cget('state'))=='normal'
        assert str(office_button.cget('state'))=='disabled'
        pdf_button.invoke();assert marker.read_text()=='pdf-only:one.pdf';marker.unlink()
        menu=tk.Menu(root,tearoff=False);app._populate_plugin_commands(menu,'document')
        assert menu.entrycget(0,'state')=='normal' and menu.entrycget(1,'state')=='disabled'
        assert app.add_office_file(str(office));app.on_tab();root.update()
        assert str(pdf_button.cget('state'))=='disabled'
        assert str(office_button.cget('state'))=='normal'
        app._invoke_plugin_command('demo','pdf-only');assert not marker.exists()
        office_button.invoke();assert marker.read_text()=='office-only:one.docx';marker.unlink()
        app.tabs.select(app.files[str(pdf)]['tab'])
        app._invoke_plugin_command('demo','pdf-only')
        assert marker.read_text()=='pdf-only:one.pdf';marker.unlink()
        other=ttk.Frame(app.tabs);app.tabs.add(other,text='工作頁');app.tabs.select(other);app.on_tab();root.update()
        assert str(pdf_button.cget('state'))=='disabled' and str(office_button.cget('state'))=='disabled'
        menu.destroy()
        data['commands'][0]['requires']='unknown'
        path.write_text(json.dumps(data),encoding='utf-8')
        from plugin_host import discover_plugins
        assert discover_plugins(plugin_root)[1]
    finally:
        for item in app.files.values():item['doc'].close()
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
