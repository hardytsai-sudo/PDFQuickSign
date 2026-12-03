import re
import tkinter as tk
from tkinter import filedialog, ttk
from .service import file_hash, build_validity_report, format_card, compare_returned, format_compare_warning

# SM-A1: 未驗證項以灰色標註（不隱藏）。
GRAY = '#8a8a8a'


def _load_signature_audit_explorer():
    """Dynamically load the signature-audit explorer (read-only reuse)."""
    import importlib.util, os, sys
    from pathlib import Path
    candidates = []
    env_dir = os.environ.get("PDFQUICKSIGN_PLUGIN_DIR")
    if env_dir:
        candidates.append(Path(env_dir) / "signature-audit" / "explorer.py")
    for base in (Path(__file__).resolve().parent, Path.cwd()):
        for parent in [base] + list(base.parents):
            candidates.append(parent / "plugins" / "signature-audit" / "explorer.py")
            candidates.append(parent / "SignatureAudit" / "explorer.py")
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location(
                "_sm_ui_explorer", str(path))
            mod = importlib.util.module_from_spec(spec)
            sys.modules["_sm_ui_explorer"] = mod
            spec.loader.exec_module(mod)
            return mod
    raise ImportError("signature-audit explorer 無法載入（外掛未安裝？）")


class Plugin:
    def __init__(self,host,parent):
        self.host=host;self.parent=parent;self.job=None
        frame=ttk.Frame(parent,padding=12);frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='簽署文件管理',font=('Microsoft JhengHei UI',14,'bold')).pack(anchor='w')
        ttk.Label(frame,text='使用現有簽章盤點、稽核與平行會簽功能；檔案雜湊用於核對內容。',wraplength=700).pack(anchor='w',pady=5)
        row=ttk.Frame(frame);row.pack(fill='x',pady=5)
        for caption,action in [('簽章狀態盤點','signature_inventory'),('稽核證據檢查','audit_evidence'),('平行會簽合併','parallel_signoffs')]:
            ttk.Button(row,text=caption,command=lambda a=action:host.invoke_tool(a)).pack(side='left',padx=(0,6))
        self.path=tk.StringVar();document=host.current_document()
        if document:self.path.set(document['path'])
        row=ttk.Frame(frame);row.pack(fill='x',pady=(12,4))
        ttk.Label(row,text='文件').pack(side='left')
        ttk.Entry(row,textvariable=self.path).pack(side='left',fill='x',expand=True,padx=5)
        ttk.Button(row,text='選擇…',command=self.pick).pack(side='left')
        row=ttk.Frame(frame);row.pack(fill='x',pady=4)
        self.expected=tk.StringVar()
        ttk.Label(row,text='預期 SHA-256（選填）').pack(side='left')
        ttk.Entry(row,textvariable=self.expected).pack(side='left',fill='x',expand=True,padx=5)
        ttk.Button(row,text='計算／核對',command=self.start).pack(side='left')
        self.output=tk.Text(frame,height=7,wrap='word');self.output.pack(fill='both',expand=True,pady=8)
        ttk.Label(frame,text='雜湊相符僅表示比對的檔案位元組一致，不能單獨證明簽署者身分或憑證信任。',wraplength=700).pack(anchor='w')

        # SM-A1: 有效性報告工作頁（逐簽章狀態卡）
        ttk.Separator(frame,orient='horizontal').pack(fill='x',pady=10)
        ttk.Label(frame,text='有效性報告（SM-A1）',font=('Microsoft JhengHei UI',12,'bold')).pack(anchor='w')
        ttk.Label(frame,text='資料來源為既有簽章盤點結果；本頁不重新驗證，未驗證項以灰色標註。',wraplength=700).pack(anchor='w',pady=(2,6))
        self.report_path=tk.StringVar()
        if document:self.report_path.set(document['path'])
        rrow=ttk.Frame(frame);rrow.pack(fill='x',pady=4)
        ttk.Label(rrow,text='報告文件').pack(side='left')
        ttk.Entry(rrow,textvariable=self.report_path).pack(side='left',fill='x',expand=True,padx=5)
        ttk.Button(rrow,text='選擇…',command=self.pick_report).pack(side='left',padx=(4,8))
        self.report_job=None
        ttk.Button(rrow,text='產生報告',command=self.start_report).pack(side='left')
        self.report_frame=tk.Frame(frame);self.report_frame.pack(fill='both',expand=True,pady=6)

        # SM-A2: 回收件比對原稿工作頁
        ttk.Separator(frame,orient='horizontal').pack(fill='x',pady=10)
        ttk.Label(frame,text='回收件比對原稿（SM-A2）',font=('Microsoft JhengHei UI',12,'bold')).pack(anchor='w')
        ttk.Label(frame,text='複用 document-compare 文字比較；偵測到差異時標註「簽後疑似改動，需人工確認」。',wraplength=700).pack(anchor='w',pady=(2,6))
        self.cmp_orig=tk.StringVar();self.cmp_ret=tk.StringVar()
        if document:self.cmp_orig.set(document['path'])
        crow=ttk.Frame(frame);crow.pack(fill='x',pady=4)
        ttk.Label(crow,text='原稿').pack(side='left')
        ttk.Entry(crow,textvariable=self.cmp_orig).pack(side='left',fill='x',expand=True,padx=5)
        ttk.Button(crow,text='選擇…',command=lambda:self._pick_cmp(self.cmp_orig)).pack(side='left')
        crow2=ttk.Frame(frame);crow2.pack(fill='x',pady=4)
        ttk.Label(crow2,text='回收件').pack(side='left')
        ttk.Entry(crow2,textvariable=self.cmp_ret).pack(side='left',fill='x',expand=True,padx=5)
        ttk.Button(crow2,text='選擇…',command=lambda:self._pick_cmp(self.cmp_ret)).pack(side='left',padx=(4,8))
        self.cmp_job=None
        ttk.Button(crow2,text='比對',command=self.start_compare).pack(side='left')
        self.cmp_frame=tk.Frame(frame);self.cmp_frame.pack(fill='both',expand=True,pady=6)

    def _pick_cmp(self,var):
        value=filedialog.askopenfilename(parent=self.parent,filetypes=[('PDF 文件','*.pdf')])
        if value:var.set(value)

    def pick(self):
        value=filedialog.askopenfilename(parent=self.parent)
        if value:self.path.set(value)
    def pick_report(self):
        value=filedialog.askopenfilename(parent=self.parent)
        if value:self.report_path.set(value)
    def start(self):
        if self.job:return
        expected=re.sub(r'[\s:]','',self.expected.get()).lower()
        if expected and not re.fullmatch(r'[0-9a-f]{64}',expected):
            self.output.delete('1.0','end');self.output.insert('end','預期 SHA-256 必須為 64 個十六進位字元。');return
        path=self.path.get();self.output.delete('1.0','end');self.output.insert('end','正在計算…')
        self.job=self.host.run_background(lambda cancel:file_hash(path,cancel),
            lambda result:self.completed(result,expected),self.failed)
    def completed(self,result,expected):
        self.job=None;self.output.delete('1.0','end')
        if result is None:self.output.insert('end','已取消');return
        status=('相符' if result==expected else '不相符') if expected else '未提供預期值'
        self.output.insert('end',f'SHA-256：{result}\n核對結果：{status}')
    def failed(self,error):
        self.job=None;self.output.delete('1.0','end');self.output.insert('end','計算失敗：'+str(error))

    # ---- SM-A1 有效性報告 ----
    def _clear_report(self):
        for w in self.report_frame.winfo_children():w.destroy()

    def start_report(self):
        if self.report_job:return
        path=self.report_path.get().strip()
        self._clear_report()
        ttk.Label(self.report_frame,text='正在盤點…',foreground=GRAY).pack(anchor='w')
        def work(cancel):
            explorer=_load_signature_audit_explorer()
            info=explorer.inspect_file(path)
            return build_validity_report(info)
        self.report_job=self.host.run_background(
            work, lambda r:self._report_done(r), self._report_failed)

    def _report_done(self,report):
        self.report_job=None
        if report is None:
            self._clear_report()
            ttk.Label(self.report_frame,text='已取消',foreground=GRAY).pack(anchor='w')
            return
        self._render_report(report)

    def _report_failed(self,error):
        self.report_job=None
        self._clear_report()
        ttk.Label(self.report_frame,text='報告失敗：'+str(error),foreground='#b00020',wraplength=700,justify='left').pack(anchor='w')

    def _render_report(self,report):
        for w in self.report_frame.winfo_children():w.destroy()
        head=ttk.Label(self.report_frame,text=f"{report['file_name']}｜{report['status']}",
                       font=('Microsoft JhengHei UI',10,'bold'))
        head.pack(anchor='w')
        if report.get('flagged'):
            note=ttk.Label(self.report_frame,text=report.get('note',''),foreground='#b00020',wraplength=700,justify='left')
            note.pack(anchor='w',pady=(4,6))
        for card in report['cards']:
            box=tk.Frame(self.report_frame,bd=1,relief='groove',padx=8,pady=5)
            box.pack(fill='x',pady=(0,6))
            # 未驗證項以灰色標註（不隱藏）
            fg=GRAY if not card.get('verified') else '#1a7f37'
            tk.Label(box,text=f"簽署者：{card['signer']}｜時間：{card['signed_at']}",
                     foreground=fg,font=('Microsoft JhengHei UI',9)).pack(anchor='w')
            tk.Label(box,text=f"完整性：{card['integrity']}｜信任鏈：{card['trust_chain']}｜撤銷：{card['revocation']}",
                     foreground=fg,font=('Microsoft JhengHei UI',9)).pack(anchor='w')
        ttk.Label(self.report_frame,
                  text='灰色項目為未驗證狀態；本報告不宣稱密碼學有效或憑證可信，請用 Adobe 或簽章查驗工具確認。',
                  foreground=GRAY,wraplength=700,justify='left').pack(anchor='w',pady=(6,0))

    # ---- SM-A2 回收件比對原稿 ----
    def _clear_cmp(self):
        for w in self.cmp_frame.winfo_children():w.destroy()

    def start_compare(self):
        if self.cmp_job:return
        orig=self.cmp_orig.get().strip();ret=self.cmp_ret.get().strip()
        if not orig or not ret:
            self._clear_cmp()
            ttk.Label(self.cmp_frame,text='請選擇原稿與回收件兩份 PDF。',foreground=GRAY).pack(anchor='w')
            return
        self._clear_cmp()
        ttk.Label(self.cmp_frame,text='正在比對…',foreground=GRAY).pack(anchor='w')
        def work(cancel):
            from .service import compare_returned
            return compare_returned(orig,ret,cancel)
        self.cmp_job=self.host.run_background(
            work, lambda r:self._cmp_done(r), self._cmp_failed)

    def _cmp_done(self,result):
        self.cmp_job=None
        if result is None:
            self._clear_cmp()
            ttk.Label(self.cmp_frame,text='已取消',foreground=GRAY).pack(anchor='w')
            return
        self._render_cmp(result)

    def _cmp_failed(self,error):
        self.cmp_job=None
        self._clear_cmp()
        ttk.Label(self.cmp_frame,text='比對失敗：'+str(error),foreground='#b00020',wraplength=700,justify='left').pack(anchor='w')

    def _render_cmp(self,result):
        for w in self.cmp_frame.winfo_children():w.destroy()
        if result.get('flagged'):
            warn=ttk.Label(self.cmp_frame,text=result.get('note',''),foreground='#b00020',
                           font=('Microsoft JhengHei UI',10,'bold'),wraplength=700,justify='left')
            warn.pack(anchor='w')
        else:
            ok=ttk.Label(self.cmp_frame,text=result.get('note',''),foreground='#1a7f37',
                         font=('Microsoft JhengHei UI',10,'bold'))
            ok.pack(anchor='w')
        # 統計列
        stats_line=''
        if result.get('similarity_pct') is not None:
            stats_line=(f"相似度 {result['similarity_pct']}%｜變更頁 "
                        f"{result.get('pages_changed',0)}/{result.get('total_pages','?')}")
        if stats_line:
            ttk.Label(self.cmp_frame,text=stats_line,foreground=GRAY).pack(anchor='w',pady=(4,2))
        # 報告內容（可捲動）
        txt=tk.Text(self.cmp_frame,height=10,wrap='word')
        sb=ttk.Scrollbar(self.cmp_frame,command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side='left',fill='both',expand=True,pady=(4,0))
        sb.pack(side='right',fill='y',pady=(4,0))
        txt.insert('1.0',result.get('report') or '（無報告內容）')
        ttk.Label(self.cmp_frame,
                  text='比對僅針對可擷取文字；掃描頁與圖像變動不在範圍內。標註「疑似改動」需人工確認，非斷言竄改。',
                  foreground=GRAY,wraplength=700,justify='left').pack(anchor='w',pady=(6,0))

    def can_close(self):return True
    def close(self):
        if self.job:self.host.cancel_job(self.job);self.job=None
        if self.report_job:self.host.cancel_job(self.report_job);self.report_job=None
        if self.cmp_job:self.host.cancel_job(self.cmp_job);self.cmp_job=None


def create_plugin(host,parent):return Plugin(host,parent)
