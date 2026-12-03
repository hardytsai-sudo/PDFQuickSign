"""Translation plugin: document action + TR-A1 glossary workspace page."""
import tkinter as tk
from tkinter import ttk


class Plugin:
    command_only = False

    def __init__(self, host, parent):
        self.host = host
        self.parent = parent
        from .service import (load_glossary, save_glossary, add_entry,
                              remove_entry, update_entry, find_entry)
        self._svc = dict(load=load_glossary, save=save_glossary,
                         add=add_entry, remove=remove_entry,
                         update=update_entry, find=find_entry)

        frame = ttk.Frame(parent, padding=12)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text='文件翻譯', font=('Microsoft JhengHei UI', 14, 'bold')).pack(anchor='w')
        ttk.Button(frame, text='開啟翻譯…', command=lambda: host.invoke_tool('translate')).pack(anchor='w', pady=(6, 0))

        # TR-A1: glossary management
        ttk.Separator(frame, orient='horizontal').pack(fill='x', pady=10)
        ttk.Label(frame, text='術語表（TR-A1）', font=('Microsoft JhengHei UI', 12, 'bold')).pack(anchor='w')
        ttk.Label(frame, text='維護「原詞→譯詞」清單；提交翻譯時隨請求帶入。儲存於本機設定。',
                  wraplength=700).pack(anchor='w', pady=(2, 6))

        self.tree = ttk.Treeview(frame, columns=('source', 'target'), show='headings', height=8)
        self.tree.heading('source', text='原詞')
        self.tree.heading('target', text='譯詞')
        self.tree.column('source', width=300)
        self.tree.column('target', width=300)
        self.tree.pack(fill='both', expand=True, pady=(0, 6))

        row = ttk.Frame(frame)
        row.pack(fill='x')
        self.src_var = tk.StringVar()
        self.tgt_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.src_var, width=20).pack(side='left', padx=(0, 4))
        ttk.Label(row, text='→').pack(side='left')
        ttk.Entry(row, textvariable=self.tgt_var, width=20).pack(side='left', padx=(4, 8))
        ttk.Button(row, text='新增', command=self._add).pack(side='left', padx=2)
        ttk.Button(row, text='更新選取', command=self._update).pack(side='left', padx=2)
        ttk.Button(row, text='刪除選取', command=self._remove).pack(side='left', padx=2)

    def _entries(self):
        return self._svc['load'](self.host)

    def _refresh(self):
        self.tree.delete(*self.tree.get_children())
        for e in self._entries():
            self.tree.insert('', 'end', values=(e['source'], e['target']))

    def _selected_index(self):
        sel = self.tree.selection()
        if not sel:
            return None
        return self.tree.index(sel[0])

    def _add(self):
        src = self.src_var.get().strip()
        tgt = self.tgt_var.get().strip()
        try:
            self._svc['add'](self.host, {'source': src, 'target': tgt})
        except ValueError as e:
            from tkinter import messagebox
            messagebox.showerror('術語表', str(e), parent=self.parent)
            return
        self.src_var.set('')
        self.tgt_var.set('')
        self._refresh()

    def _update(self):
        idx = self._selected_index()
        if idx is None:
            return
        src = self.src_var.get().strip()
        tgt = self.tgt_var.get().strip()
        try:
            self._svc['update'](self.host, idx, {'source': src, 'target': tgt})
        except ValueError as e:
            from tkinter import messagebox
            messagebox.showerror('術語表', str(e), parent=self.parent)
            return
        self.src_var.set('')
        self.tgt_var.set('')
        self._refresh()

    def _remove(self):
        idx = self._selected_index()
        if idx is None:
            return
        try:
            self._svc['remove'](self.host, idx)
        except ValueError as e:
            from tkinter import messagebox
            messagebox.showerror('術語表', str(e), parent=self.parent)
            return
        self._refresh()

    def can_close(self):
        return True

    def close(self):
        pass


def create_plugin(host, parent):
    return Plugin(host, parent)
