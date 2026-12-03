from tkinter import filedialog, messagebox, ttk
import tkinter as tk
from .service import compare, format_stats, export_report, build_report_filename


class Plugin:
    def __init__(self,host,parent):
        self.host=host;self.parent=parent;self.job=None
        self.frame=ttk.Frame(parent,padding=10);self.frame.pack(fill='both',expand=True)
        self.left=tk.StringVar();self.right=tk.StringVar()
        document=host.current_document()
        if document and document.get('path','').lower().endswith('.pdf'):self.left.set(document['path'])
        for label,variable in (('原稿',self.left),('比較文件',self.right)):
            row=ttk.Frame(self.frame);row.pack(fill='x',pady=3)
            ttk.Label(row,text=label,width=9).pack(side='left')
            ttk.Entry(row,textvariable=variable).pack(side='left',fill='x',expand=True)
            ttk.Button(row,text='選擇…',command=lambda v=variable:self.pick(v)).pack(side='left',padx=4)
        row=ttk.Frame(self.frame);row.pack(fill='x',pady=5)
        ttk.Button(row,text='比較文字',command=self.start).pack(side='left')
        ttk.Button(row,text='取消',command=self.cancel).pack(side='left',padx=5)
        ttk.Label(row,text='比較文字與頁數；圖像、排版及簽章狀態不在此比較範圍。').pack(side='left',padx=5)
        self.stats_var=tk.StringVar(value='')
        self.stats_label=ttk.Label(self.frame,textvariable=self.stats_var,anchor='w')
        self.stats_label.pack(fill='x',pady=(6,0))
        self.output=tk.Text(self.frame,wrap='word');self.output.pack(fill='both',expand=True)
        row=ttk.Frame(self.frame);row.pack(fill='x',pady=(5,0))
        ttk.Button(row,text='匯出報告…',command=self.export).pack(side='left')
        self.export_status=tk.StringVar(value='')
        ttk.Label(row,textvariable=self.export_status).pack(side='left',padx=5)
    def pick(self,var):
        path=filedialog.askopenfilename(parent=self.parent,filetypes=[('PDF','*.pdf')])
        if path:var.set(path)
    def start(self):
        if self.job:return
        left,right=self.left.get(),self.right.get()
        self.output.delete('1.0','end');self.output.insert('end','正在比較…')
        self.stats_var.set('')
        self._last_stats={}
        self.job=self.host.run_background(lambda cancel:compare(left,right,cancel,self._last_stats),self.completed,self.failed)
    def completed(self,result):
        self.job=None;self.output.delete('1.0','end')
        if not result:self.output.insert('end','已取消');return
        self._last_report=result
        line=format_stats(self._last_stats)
        if line:
            self.stats_var.set(line)
            self.output.insert('end',line+'\n\n')
        self.output.insert('end',result)
    def export(self):
        report=getattr(self,'_last_report',None)
        if not report:
            messagebox.showinfo('匯出報告','請先完成一次比較再匯出。',parent=self.parent);return
        path=filedialog.asksaveasfilename(parent=self.parent,defaultextension='.html',
            filetypes=[('HTML','*.html'),('PDF','*.pdf')],title='匯出比較報告',
            initialfile=build_report_filename(self.left.get(),self.right.get(),'html'))
        if not path:return
        try:
            export_report(report,self._last_stats or None,self.left.get(),self.right.get(),path)
            self.export_status.set('已匯出：'+path)
        except Exception as exc:
            messagebox.showerror('匯出報告','匯出失敗：'+str(exc),parent=self.parent)
    def failed(self,error):
        self.job=None;self.output.delete('1.0','end');self.output.insert('end','比較失敗：'+str(error))
    def cancel(self):
        if self.job:self.host.cancel_job(self.job);self.job=None;self.output.insert('end','\n已取消。')
    def can_close(self):return True
    def close(self):self.cancel()


def create_plugin(host,parent):return Plugin(host,parent)
