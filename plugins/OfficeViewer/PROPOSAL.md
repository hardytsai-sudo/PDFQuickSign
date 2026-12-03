# PDFQuickSign Office 文件檢視器外掛介面提案（草稿）

> 狀態：草稿。PDFQuickSign 外掛框架尚未定案，本文為開發用介面契約草案，非最終規格。
> 本專案目前僅在「測試宿主」（Test Host）中驗證；未實際嵌入 PDFQuickSign 主視窗前，不得宣稱已完成整合。

## 1. 目標與範圍

### 1.1 目標
- 在 PDFQuickSign **主視窗內**提供 .docx / .xlsx / .pptx 的原生預覽（Tkinter Canvas + PNG 渲染）。
- 提供 Office → PDF 轉換功能，供 PDFQuickSign 嵌入簽章流程。
- **使用者端不需要安裝 Microsoft Office、LibreOffice、Python 或任何系統依賴**；所有解析/渲染引擎打包在外掛內。

### 1.2 範圍（第一階段）
| 項目 | 說明 |
|------|------|
| docx 預覽 | 逐頁渲染 PNG，Tkinter 顯示，支援翻頁/縮放 |
| xlsx 預覽 | 指定工作表 + 範圍渲染 PNG，支援切換工作表 |
| pptx 預覽 | 逐投影片渲染 PNG，支援切換投影片 |
| Office → PDF | docx/xlsx/pptx 轉為多頁 PDF（供簽章嵌入） |
| CJK 字型 | 內建中文字型，免系統安裝 |

### 1.3 非目標（第一階段）
- Office 文件編輯功能（僅檢視與轉換）。
- .doc / .xls / .ppt（舊版二進位格式）支援。
- 高保真度排版還原（betteroffice 為近似渲染，非像素級忠實）。

## 2. 技術選型與授權

### 2.1 核心引擎：betteroffice（Rust → Python wheel）

| 套件 | 版本 | 授權 | wheel 大小 (win_amd64) |
|------|------|------|------------------------|
| betteroffice-docx | 0.3.0 | Apache-2.0 | 15.4 MB |
| betteroffice-xlsx | 0.3.0 | Apache-2.0 | 6.2 MB |
| betteroffice-pptx | 0.3.0 | Apache-2.0 | 8.0 MB |
| betteroffice-fonts-cjk | 0.4.2 | —（字型資產） | 26.7 MB |

- **純 wheel**（`cp39-abi3-win_amd64.whl`），含 Rust 編譯的 `.pyd`，免系統依賴。
- Apache-2.0 授權，可自由分發、修改、商業使用。
- 內建 CJK 字型（Noto Sans CJK 子集），中文字檔渲染無需系統字型。

### 2.2 PDF 組裝：ReportLab

| 套件 | 版本 | 授權 | 說明 |
|------|------|------|------|
| reportlab | 5.1.2 | BSD | 純 Python，將 PNG 頁面組裝為多頁 PDF |

- 選擇 ReportLab 而非 PyMuPDF（AGPL/commercial dual license）以避免授權污染。
- ReportLab `canvas.drawImage` 可精確控制每頁尺寸與圖片位置。

### 2.3 輔助套件（僅用於 Test Host 產生測試檔案，非外掛依賴）
- python-docx 1.2.0、openpyxl 3.1.5、python-pptx 1.0.2：產生 .docx/.xlsx/.pptx 測試檔。

### 2.4 授權摘要
所有外掛運行時依賴（betteroffice × 3 + fonts-cjk + reportlab）均為 **Apache-2.0 / BSD**，可自由打包分發。無 AGPL、GPL 或商業授權污染。

## 3. 架構總覽

```
┌─────────────────────────────────────────────────────┐
│              PDFQuickSign (Host)                     │
│  ┌────────────────────────────────────────────────┐ │
│  │         Host API (abstract, 共用)               │ │
│  │  - workspace_root / read_file / save_file      │ │
│  │  - emit_event / on_event                       │ │
│  └─────────────────────┬──────────────────────────┘ │
│                        │                            │
│  ┌─────────────────────▼──────────────────────────┐ │
│  │        Office Viewer Plugin                     │ │
│  │  ┌──────────────┐  ┌─────────────────────────┐ │ │
│  │  │ Renderer     │  │ PDF Assembler           │ │ │
│  │  │ (betteroffice)│  │ (reportlab canvas)      │ │ │
│  │  └──────┬───────┘  └────────────┬────────────┘ │ │
│  │         │ PNG bytes             │ PDF bytes     │ │
│  │  ┌──────▼───────────────────────▼────────────┐ │ │
│  │  │        Tkinter Viewer Panel               │ │ │
│  │  │  - 翻頁 / 縮放 / 工作表切換 / 投影片切換    │ │ │
│  │  └───────────────────────────────────────────┘ │ │
│  └────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────┘
```

### 3.1 資料流
```
使用者開啟 .docx
  → Plugin.open_document(rel_path)
    → betteroffice Document.open_path()
    → doc.sections() 取得總頁數（近似：以段落數估算）
    → doc.render_png({'page': N}, scale=2.0) 逐頁渲染
    → Tkinter Canvas 顯示 PNG（PhotoImage）

使用者點選「轉為 PDF」
  → Plugin.convert_to_pdf(rel_path, out_rel_path)
    → 逐頁 render_png(scale=2.0)
    → reportlab canvas: 每頁 A4，drawImage 置入
    → host.save_file(out_rel_path, pdf_bytes)
```

## 4. 介面契約

### 4.1 Plugin 入口
```python
def load(host: HostInterface) -> OfficeViewerHandle: ...
```

`HostInterface` 與 Mermaid 外掛共用同一份 `plugin/host_interface.py`（workspace IO + event bus）。Office Viewer 不需要 AI service。

### 4.2 OfficeViewerHandle
```python
class OfficeViewerHandle:
    def open_document(self, rel_path: str) -> DocumentInfo: ...
    """開啟 .docx/.xlsx/.pptx，回傳文件資訊（頁數/工作表/投影片數）。"""

    def render_page(self, doc_id: str, index: int, scale: float = 2.0) -> bytes:
        """渲染指定頁/工作表/投影片為 PNG bytes。"""

    def page_count(self, doc_id: str) -> int: ...
    """docx: 總頁數；xlsx: 工作表數；pptx: 投影片數。"""

    def list_sheets(self, doc_id: str) -> list[str]: ...
    """xlsx 專用：回傳工作表名稱列表。其他格式回傳空列表。"""

    def convert_to_pdf(self, rel_path: str, out_rel_path: str, scale: float = 2.0) -> int:
        """Office → PDF 轉換，回傳頁數。PDF 寫入 workspace。"""

    def close_document(self, doc_id: str) -> None: ...
    """釋放 betteroffice 物件記憶體。"""

    def unload(self) -> None: ...
```

### 4.3 DocumentInfo
```python
@dataclass
class DocumentInfo:
    doc_id: str            # 內部識別碼（uuid）
    rel_path: str          # workspace 相對路徑
    format: Literal["docx", "xlsx", "pptx"]
    page_count: int        # 頁數 / 工作表數 / 投影片數
    sheets: list[str]      # xlsx 工作表名稱；其他格式為 []
    warnings: list[str]    # betteroffice 解析警告（如 unsupported features）
```

## 5. 渲染規格

### 5.1 docx
- **API**：`Document.open_path(path)` → `doc.render_png({'page': N}, scale=S)` → `Png.write(path)` / `Png.data`
- **頁碼**：0-based（`{'page': 0}` = 第一頁）。超出範圍會拋 `RenderError: page ordinal N is out of range`。
- **總頁數**：betteroffice 無直接 API；以 `doc.sections()` + 段落數估算，或逐頁嘗試渲染直到 `RenderError` 為止（快取結果）。
- **Scale**：建議 2.0（A4 @ ~192 DPI），PDF 嵌入用。

### 5.2 xlsx
- **API**：`Workbook.open_path(path)` → `wb.render_png({'sheet': name_or_index, 'range': 'used'}, scale=S)`
- **Target 類型**：`PngRangeTarget`（`{'sheet': str|int, 'range': 'used'|'A1:H40'|dict}`）或 `ViewportTarget`。
- **工作表切換**：`wb.sheet_names` 回傳名稱列表；`set_active_sheet(name)` 切換。
- **範圍**：`'used'` = 有資料的區域；也可指定 A1 字串或 `RangeAddress` dict。

### 5.3 pptx
- **API**：`Presentation.open_path(path)` → `prs.render_png({'slide': N}, scale=S, background='slide')`
- **Target 類型**：`PngTarget`（`{'slide': int}`）；0-based。
- **投影片數**：`prs.slide_count`。
- **背景**：`background='slide'` 使用投影片背景色/圖；`'white'` 強制白底。

### 5.4 Png 物件
- `Png.data` → `bytes`（PNG 格式）
- `Png.write(path)` → 寫入檔案
- 可轉 Tkinter：`Image.open(io.BytesIO(png.data))` → `ImageTk.PhotoImage(img)`

## 6. Office → PDF 轉換規格

### 6.1 流程
```
1. 開啟文件（betteroffice）
2. 逐頁 render_png(scale=2.0) → PNG bytes
3. reportlab canvas (A4 portrait, 595×842 pt)：
   - 計算圖片置入尺寸（維持比例，置中）
   - canvas.drawImage(BytesIO(png), x, y, w, h)
   - canvas.showPage() 每頁
4. canvas.save() → PDF bytes
5. host.save_file(out_rel_path, pdf_bytes)
```

### 6.2 頁面尺寸策略
| 來源格式 | PDF 頁面 | 說明 |
|----------|----------|------|
| docx | A4 portrait (595×842 pt) | betteroffice 以 A4 為預設版面 |
| xlsx | A4 landscape (842×595 pt) | 試算表通常橫向較寬 |
| pptx | 自訂（依投影片比例） | 預設 16:9 → 720×405 pt；可選 A4 |

### 6.3 解析度
- `scale=2.0`：A4 docx 約 1632×2112 px（~192 DPI），PDF 檔案約 19–60 KB/頁。
- `scale=3.0`：更高解析度，適合高品質簽章場景。

## 7. Tkinter Viewer 設計

### 7.1 元件結構
```
Frame (viewer_panel)
├── Toolbar
│   ├── [◀] [▶] 翻頁按鈕
│   ├── Page X / Y Label
│   ├── Zoom: [-] [100%] [+]
│   └── [轉為 PDF] 按鈕
├── Canvas (scrollable)
│   └── PhotoImage (PNG 渲染結果)
└── Status Bar
    └── 警告訊息 / 載入狀態
```

### 7.2 xlsx 額外元件
- 工作表選擇框（Combobox），切換時重新渲染。

### 7.3 pptx 額外元件
- 投影片縮圖列（左側垂直，小 PNG 預覽）。

### 7.4 效能考量
- **快取**：已渲染頁面以 `(doc_id, index, scale)` 為 key 快取 PNG bytes，翻頁不重複渲染。
- **背景執行緒**：大文件逐頁渲染在 worker thread，避免阻塞 UI；完成後 `canvas.after(0, ...)` 回主線程更新。
- **記憶體**：`close_document()` 釋放 betteroffice 物件；快取上限（如 20 頁）FIFO 淘汰。

## 8. 錯誤處理

| 情境 | 行為 |
|------|------|
| 檔案不存在 | `FileNotFoundError` → UI 顯示「找不到檔案」 |
| 非支援格式（.doc/.xls/.ppt） | 開啟時偵測副檔名，拒絕並提示「僅支援 .docx/.xlsx/.pptx」 |
| betteroffice 解析失敗（損毀/加密） | 拋出 `DocxError`/`ParseError` → UI 顯示錯誤，不崩潰 |
| 渲染超出範圍（page out of range） | 快取有效頁數；UI 禁用超出範圍的翻頁按鈕 |
| CJK 字型缺失（極罕見） | betteroffice 內建 fallback；`warnings` 列表記錄替代字型 |
| PDF 轉換失敗 | 回傳錯誤訊息，不產生部分 PDF 檔案 |

## 9. 權限與安全
- 外掛僅可存取 `workspace_root()` 內的檔案（與 Mermaid 外掛相同規則）。
- betteroffice 開啟的文件為唯讀操作；`convert_to_pdf` 輸出路徑須在 workspace 內。
- PDF 輸出檔名建議：`{原名}_converted.pdf`，避免覆蓋原檔。

## 10. 測試策略
- **Unit**（純 Python，無 UI）：
  - 產生 .docx/.xlsx/.pptx 測試檔 → betteroffice 開啟 → render_png → 驗證 PNG bytes 非空、尺寸正確。
  - `convert_to_pdf` → 驗證輸出 PDF header (`%PDF-`)、頁數正確。
  - 錯誤情境：不存在檔案、損毀檔案、超範圍頁碼。
- **Integration**：Test Host 啟動外掛 → 開啟文件 → 翻頁/切換工作表 → 轉 PDF → 在 Test Host 中顯示 PDF 預覽。
- **Manual**：Tkinter Viewer 操作（縮放、翻頁、工作表切換、投影片切換）。

## 11. 目錄結構（規劃）
```
PDFQuickSign-Mermaid-Plugin/
├── OFFICE_VIEWER_PROPOSAL.md          # 本文
├── plugin/
│   ├── __init__.py
│   ├── host_interface.py              # 共用 HostInterface ABC（與 Mermaid 外掛相同）
│   └── office_viewer/
│       ├── __init__.py                # load(host) → OfficeViewerHandle
│       ├── handle.py                  # OfficeViewerHandle 實作
│       ├── renderer.py                # betteroffice 渲染封裝（docx/xlsx/pptx）
│       ├── pdf_assembler.py           # reportlab PDF 組裝
│       └── viewer_ui.py               # Tkinter Viewer Panel
├── test_host/
│   ├── host_impl.py                   # Test Host（共用，擴充 Office Viewer 入口）
│   └── main.py                        # Tkinter 主視窗（新增 Office Viewer tab）
├── tests/
│   ├── test_office_renderer.py        # 三種格式渲染測試
│   ├── test_pdf_assembler.py          # PDF 轉換測試
│   └── fixtures/                      # 測試用 .docx/.xlsx/.pptx（自動產生）
```

## 12. 依賴打包（分發時）
```
外掛分發包（~60 MB 壓縮前）：
├── betteroffice_docx/          (15.4 MB, .pyd + Python wrapper)
├── betteroffice_xlsx/          (6.2 MB)
├── betteroffice_pptx/          (8.0 MB)
├── betteroffice_fonts_cjk/     (26.7 MB, Noto Sans CJK 子集)
├── reportlab/                  (~5 MB, 純 Python)
└── plugin/office_viewer/       (<1 MB, 本專案程式碼)
```

## 13. 已驗證事實（2026-11-27）
- [x] betteroffice-docx/xlsx/pptx 0.3.0 安裝成功（Python 3.14.6, win_amd64）。
- [x] docx `render_png({'page': 0}, scale=2.0)` → 94 KB PNG（A4，含 CJK 文字+表格）。
- [x] xlsx `render_png({'sheet': 'Sheet1', 'range': 'used'}, scale=2.0)` → 19 KB PNG。
- [x] pptx `render_png({'slide': 0}, scale=2.0)` → 85 KB PNG（含 CJK 文字）。
- [x] reportlab 5.1.2 將 PNG 組裝為 PDF → 19 KB，header `%PDF-` 正確。
- [x] PyMuPDF 排除：AGPL/commercial dual license，不適合分發。
- [x] betteroffice-fonts-cjk 0.4.2 可下載（26.7 MB wheel）。

## 14. 待確認事項
- [ ] PDFQuickSign 主視窗的 tab/panel 嵌入點是否支援動態載入 Tkinter Frame？
- [ ] xlsx 大範圍（>500 列）渲染效能與記憶體上限？betteroffice `max_width`/`max_height` 參數可否限制輸出尺寸？
- [ ] docx 總頁數估算精度：是否需要更精確的算法（逐頁嘗試 vs. 段落密度估算）？
- [ ] pptx 投影片縮圖列：是否所有投影片都需預渲染，還是延遲載入？
- [ ] 分發格式：PyInstaller 單一 exe / zip + embedded Python / 其他？
