import tkinter as tk
from tkinter import filedialog, ttk
from .service import run_ocr, check_signature_status


class Plugin:
    def __init__(self,host,parent):
        self.host=host;self.parent=parent;self.job=None;self.paths=[]
        self.mode='ocr'
        frame=ttk.Frame(parent,padding=10);frame.pack(fill='both',expand=True)
        controls=ttk.Frame(frame);controls.pack(fill='x')
        ttk.Button(controls,text='選擇 PDF',command=self.choose).pack(side='left')
        ttk.Button(controls,text='輸出資料夾',command=self.folder).pack(side='left',padx=4)
        self.mode_var=tk.StringVar(value='ocr')
        ttk.Radiobutton(controls,text='批次 OCR',variable=self.mode_var,value='ocr',command=self.set_mode).pack(side='left',padx=4)
        ttk.Radiobutton(controls,text='簽章檢查',variable=self.mode_var,value='signature',command=self.set_mode).pack(side='left',padx=4)
        self.start_btn=ttk.Button(controls,text='開始 OCR',command=self.start);self.start_btn.pack(side='left',padx=4)
        ttk.Button(controls,text='取消',command=self.cancel).pack(side='left')
        self.path_label=ttk.Label(frame,text='尚未選擇文件及輸出資料夾');self.path_label.pack(anchor='w',pady=5)
        self.desc_label=ttk.Label(frame,text='使用本機繁中／英文 OCR；不覆寫原稿。取消後已完成的檔案會保留。')
        self.desc_label.pack(anchor='w')
        self.output=tk.Text(frame,wrap='word');self.output.pack(fill='both',expand=True,pady=5)
        self.target=''
    def set_mode(self):
        self.mode=self.mode_var.get()
        if self.mode=='ocr':
            self.start_btn.configure(text='開始 OCR')
            self.desc_label.configure(text='使用本機繁中／英文 OCR；不覆寫原稿。取消後已完成的檔案會保留。')
        else:
            self.start_btn.configure(text='開始檢查')
            self.desc_label.configure(text='批次檢查 PDF 簽章狀態；不修改原稿。取消後已完成的項目會保留。')
    def choose(self):
        chosen=filedialog.askopenfilenames(parent=self.parent,filetypes=[('PDF','*.pdf')])
        if chosen:self.paths=list(chosen);self.refresh()
    def folder(self):
        selected=filedialog.askdirectory(parent=self.parent)
        if selected:self.target=selected;self.refresh()
    def refresh(self):self.path_label.configure(text=f'{len(self.paths)} 個文件｜輸出：{self.target or "尚未選擇"}')
    def start(self):
        if self.job:return
        self.output.delete('1.0','end');self.output.insert('end','正在處理；完成後列出每個結果。')
        paths,target=tuple(self.paths),self.target
        if self.mode=='ocr':
            self.job=self.host.run_background(lambda cancel:run_ocr(paths,target,cancel),self.completed,self.failed,on_progress=self.progress)
        else:
            self.job=self.host.run_background(lambda cancel:check_signature_status(paths,target,cancel),self.completed,self.failed,on_progress=self.progress)
    def progress(self,value):
        self.output.delete('1.0','end')
        self.output.insert('end',f"正在處理 {value['index']}/{value['total']}：{value['name']}")
    def completed(self,records):
        self.job=None;self.output.delete('1.0','end')
        for name,result in records:self.output.insert('end',name+'：'+result+'\n')
    def failed(self,error):self.job=None;self.output.insert('end','\n失敗：'+str(error))
    def cancel(self):
        if self.job:self.host.cancel_job(self.job);self.job=None;self.output.insert('end','\n已要求取消；目前作業可能仍在結束。')
    def can_close(self):return True
    def close(self):self.cancel()


def create_plugin(host,parent):return Plugin(host,parent)
