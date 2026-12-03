import json
import tkinter as tk
import zipfile

from quick_sign import QuickSign


def test_file_menu_new_save_and_install_plugin(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    plugins=tmp_path/'plugins'; archive=tmp_path/'plugin.zip'; output=tmp_path/'new.pdf'
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('plugin.json',json.dumps({'id':'demo','name':'Demo','version':'1','api_version':1,'entry':'plugin.py'}))
        z.writestr('plugin.py','def create_plugin(host,parent): return object()\n')
    monkeypatch.setattr('quick_sign.filedialog.askopenfilename',lambda **kw:str(archive))
    monkeypatch.setattr('quick_sign.filedialog.asksaveasfilename',lambda **kw:str(output))
    monkeypatch.setattr('quick_sign.messagebox.askyesno',lambda *a,**k:True)
    monkeypatch.setattr('quick_sign.messagebox.showinfo',lambda *a,**k:None)
    errors=[];monkeypatch.setattr('quick_sign.messagebox.showerror',lambda *a,**k:errors.append(a))
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    try:
        monkeypatch.setattr(app,'_plugin_root',lambda:plugins)
        _,file_menu,edit,_,_=app._main_menus
        root.update_idletasks()
        menu_bar = root.nametowidget(root.cget('menu'))
        top_labels = [menu_bar.entrycget(i, 'label') for i in range(menu_bar.index('end') + 1)]
        assert '設定' in top_labels and '外掛' not in top_labels
        assert app._main_settings_menu.entrycget(2, 'label') == '外掛'
        assert app._main_settings_menu.type(2) == 'cascade'
        assert int(app._main_toolbar.cget('height')) <= 80
        assert app._quick_save_button.winfo_reqheight() <= int(app._main_toolbar.cget('height'))
        file_menu.invoke(0)
        assert len(app.files)==1 and app.files[app.active]['unsigned_edit_document']
        app.on_tab();app._update_main_menus();assert file_menu.entrycget(2,'state')=='normal'
        assert str(app._quick_save_button.cget('state'))=='normal'
        file_menu.invoke(2);assert output.is_file()
        app._main_plugin_menu.invoke(1);assert (plugins/'demo'/'plugin.json').is_file() and not errors
        assert all('外掛' not in file_menu.entrycget(i,'label')
                   for i in range(file_menu.index('end')+1) if file_menu.type(i) != 'separator')
        other=tk.Frame(app.tabs);app.tabs.add(other,text='Other');app.tabs.select(other)
        app.on_tab();app._update_main_menus();assert file_menu.entrycget(2,'state')=='disabled'
        assert str(app._quick_save_button.cget('state'))=='disabled'
        assert str(app._quick_edit_button.cget('state'))=='disabled'
        warnings=[];monkeypatch.setattr('quick_sign.messagebox.showwarning',lambda *a,**k:warnings.append(a))
        assert app.save_current() is None and warnings
    finally:
        for item in app.files.values():item['doc'].close()
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
