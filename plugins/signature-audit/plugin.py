"""SA-A1 批次盤點結果彙總工作頁。

UI 型 Plugin：資料夾掃描 → Treeview 彙總表 + 統計列 + CSV 匯出。
複用 service.scan_folder / summarize / filter_rows / export_csv，
不重複實作稽核邏輯（inspect_file 仍由 explorer 提供）。
"""
from tkinter import filedialog, ttk
import tkinter as tk
from pathlib import Path

try:
    from .service import (scan_folder, summarize, format_summary, filter_rows,
                          export_csv, check_ltv)
except ImportError:
    from service import (scan_folder, summarize, format_summary, filter_rows,
                         export_csv, check_ltv)


class Plugin:
    COLUMNS = ("name", "status", "signers", "signed_at", "count", "verification", "ltv")
    HEADERS = {"name": "檔案名稱", "status": "簽署狀態", "signers": "簽署人",
               "signed_at": "簽署時間", "count": "筆數", "verification": "驗證狀態",
               "ltv": "長期有效性（LTV）"}

    def __init__(self, host, parent):
        self.host = host
        self.parent = parent
        self.job = None
        self._rows = []
        self._all_rows = []
        self._inline_action_widgets = []

        self.frame = ttk.Frame(parent, padding=10)
        self.frame.pack(fill="both", expand=True)

        # 資料夾選擇列
        row = ttk.Frame(self.frame)
        row.pack(fill="x", pady=(0, 6))
        ttk.Label(row, text="盤點資料夾", width=10).pack(side="left")
        self.folder_var = tk.StringVar()
        doc = host.current_document()
        if doc and doc.get("path"):
            self.folder_var.set(str(Path(doc["path"]).parent))
        ttk.Entry(row, textvariable=self.folder_var).pack(side="left", fill="x", expand=True)
        for text, cmd in (("選擇…", self._pick_folder), ("掃描", self._start), ("取消", self._cancel)):
            btn = ttk.Button(row, text=text, command=cmd)
            btn.pack(side="left", padx=3)
            self._inline_action_widgets.append(btn)

        # 篩選列
        frow = ttk.Frame(self.frame)
        frow.pack(fill="x", pady=(0, 6))
        ttk.Label(frow, text="狀態").pack(side="left")
        self.filter_var = tk.StringVar(value="全部")
        self._filter_box = ttk.Combobox(frow, textvariable=self.filter_var, state="readonly",
                                        width=10, values=("全部", "已簽署", "未簽署", "需檢查"))
        self._filter_box.pack(side="left", padx=(4, 12))
        self._filter_box.bind("<<ComboboxSelected>>", lambda e: self._render())
        ttk.Label(frow, text="搜尋").pack(side="left")
        self.search_var = tk.StringVar()
        self._search_entry = ttk.Entry(frow, textvariable=self.search_var, width=22)
        self._search_entry.pack(side="left", padx=(4, 0))
        self._search_entry.bind("<Return>", lambda e: self._render())
        self.search_var.trace_add("write", lambda *_: self._render())

        # 統計列
        self.stats_var = tk.StringVar(value="")
        ttk.Label(self.frame, textvariable=self.stats_var, anchor="w",
                  font=("Microsoft JhengHei UI", 9, "bold")).pack(fill="x", pady=(0, 4))

        # Treeview 彙總表
        body = ttk.Frame(self.frame)
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(body, columns=self.COLUMNS, show="headings", selectmode="browse")
        widths = {"name": 280, "status": 140, "signers": 220, "signed_at": 140,
                  "count": 50, "verification": 170, "ltv": 150}
        for col in self.COLUMNS:
            self.tree.heading(col, text=self.HEADERS[col])
            self.tree.column(col, width=widths.get(col, 100), anchor="w")
        vsb = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # 底部：狀態與備用匯出鈕
        brow = ttk.Frame(self.frame)
        brow.pack(fill="x", pady=(6, 0))
        export_btn = ttk.Button(brow, text="匯出 CSV", command=self._export_csv)
        export_btn.pack(side="left")
        self._inline_action_widgets.append(export_btn)
        self.status_var = tk.StringVar(value="選擇資料夾後按「開始掃描」進行批次盤點（唯讀，不修改檔案）")
        ttk.Label(brow, textvariable=self.status_var, anchor="w").pack(side="left", padx=10)

    def ribbon_actions(self):
        """Expose native ribbon buttons for the main application toolbar."""
        return [
            ("選擇資料夾", "folder", "選擇要盤點簽章狀態的資料夾", self._pick_folder),
            ("開始掃描", "search", "掃描資料夾內所有文件的簽章與 LTV 狀態", self._start),
            ("取消掃描", "dismiss", "取消目前進行中的掃描作業", self._cancel),
            ("匯出 CSV", "save", "將目前的盤點彙總結果匯出為 CSV 檔案", self._export_csv),
        ]

    def set_ribbon_hosted(self, hosted=True):
        """Hide redundant inline buttons when actions live in the main ribbon."""
        for widget in self._inline_action_widgets:
            try:
                if hosted:
                    widget.pack_forget()
                elif not widget.winfo_manager():
                    widget.pack(side="left", padx=3)
            except tk.TclError:
                pass

    def _pick_folder(self):
        path = filedialog.askdirectory(parent=self.parent)
        if path:
            self.folder_var.set(path)

    def _start(self):
        if self.job:
            return
        folder = self.folder_var.get().strip()
        if not folder:
            self._pick_folder()
            folder = self.folder_var.get().strip()
            if not folder:
                self.status_var.set("請先選擇資料夾。")
                return
        self._all_rows = []
        self._render()
        self.status_var.set("掃描中…")
        self.job = self.host.run_background(
            lambda cancel: scan_folder(folder, cancel=cancel),
            self._completed, self._failed)

    def _completed(self, result):
        self.job = None
        if result is None:
            self.status_var.set("已取消。")
            return
        self._all_rows = result
        stats = summarize(result)
        self.stats_var.set(format_summary(stats))
        self._render()
        self.status_var.set(f"完成：{len(result)} 份文件。")

    def _failed(self, error):
        self.job = None
        self.status_var.set("掃描失敗：" + str(error))

    def _cancel(self):
        if self.job:
            self.host.cancel_job(self.job)
            self.job = None
            self.status_var.set("取消中…")

    def _render(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        rows = filter_rows(self._all_rows, mode=self.filter_var.get(),
                           search=self.search_var.get())
        rows.sort(key=lambda r: str(r.get("name", "")).casefold())
        self._rows = rows
        for r in rows:
            ltv_label = ""
            if int(r.get("count", 0) or 0) > 0:
                try:
                    ltv = check_ltv(r.get("details") or [])
                    ltv_label = ltv["label"]
                except Exception:
                    ltv_label = ""
            self.tree.insert("", "end", values=(
                r.get("name", ""), r.get("status", ""), r.get("signers", "—"),
                r.get("signed_at", "—"), r.get("count", 0), r.get("verification", ""),
                ltv_label))

    def _export_csv(self):
        if not self._rows:
            self.status_var.set("沒有可匯出的結果。")
            return
        path = filedialog.asksaveasfilename(
            parent=self.parent, defaultextension=".csv",
            filetypes=[("CSV", "*.csv")], title="匯出盤點結果")
        if not path:
            return
        try:
            export_csv(self._rows, path)
            self.status_var.set(f"已匯出：{Path(path).name}")
        except OSError as exc:
            self.status_var.set("匯出失敗：" + str(exc))

    def can_close(self):
        return True

    def close(self):
        self._cancel()


def create_plugin(host, parent):
    return Plugin(host, parent)
