"""Small native example; no network, disk writes or PDF mutation."""
from tkinter import ttk


def create_plugin(host, parent):
    return ExamplePlugin(host, parent)


class ExamplePlugin:
    def __init__(self, host, parent):
        self.host = host
        ttk.Label(parent, text='PDFQuickSign 原生外掛示範', font=('Microsoft JhengHei UI', 16)).pack(pady=18)
        self.label = ttk.Label(parent, text='目前文件：尚未查詢')
        self.label.pack(pady=8)
        ttk.Button(parent, text='查看目前文件', command=self.refresh).pack(pady=5)

    def refresh(self):
        document = self.host.current_document()
        self.label.configure(text='目前文件：' + (document['name'] if document else '尚未選擇'))

    def on_focus(self):
        self.host.set_status('外掛框架示範已開啟')

    def can_close(self):
        return True

    def close(self):
        pass
