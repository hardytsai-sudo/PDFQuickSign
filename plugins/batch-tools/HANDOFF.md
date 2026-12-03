# 批次工具外掛交接

- 狀態：初版已安裝到 `D:\ViberCoding\PDFQuickSign\plugins\batch-tools`。目前僅提供本機繁中／英文批次 OCR、逐檔進度及結果清單；輸出使用不重複檔名，不覆寫原檔或既有檔案。
- 測試：`tests/test_new_feature_plugins.py` 已用真實本機 OCR 測試輸出、原檔保留、檔名衝突及失敗記錄。取消為合作式，目前頁面的 OCR 可能先完成；已輸出的檔案保留。
- 缺失／下一步：批次轉換、壓縮、簽章狀態及 AI PC 引擎尚未實作。應補上逐檔錯誤、可重試、取消後完整報告、效能與不同頁面大小測試，並沿用主程式既有簽章保護。
- 2026-11-28 盤點：`discover_plugins` 正常發現（v0.1.0）；load/close 驗證通過（UI 型）。開發版 plugin.py/service.py 與安裝版 byte-identical，plugin.json 版本 SYNCED。核心測試 32/32 pass（含 `test_new_feature_plugins.py` 批次 OCR 真實測試）。Tcl/Tk 批次污染為已知環境限制（見主程式 BLOCKED_ITEMS.md），conftest.py autouse fixture 已降低發生率。

## 2026-11-30 BT-A5 批次簽章狀態檢查（修復驗收）

- 功能：`service.check_signature_status(paths, output_dir, cancel)` 複用 SignatureAudit `explorer.inspect_file`（唯讀），逐檔回報進度、合作式取消、逐檔錯誤記錄。
- 本輪修復：
  - service.py：取消已設定時直接回傳空列表（不觸發 explorer 載入）；module-level `explorer` 可被測試 mock 注入，否則走 `_load_explorer()` 動態載入（含 `PDFQUICKSIGN_PLUGIN_DIR` 環境變數候選路徑）。
  - tests/test_check_signature_status.py：修正 `test_cancel_before_start_returns_empty` 的 patch 方式（原先 `patch("service.explorer.inspect_file", create=True)` 在 module attribute 不存在時解析失敗）。
- 測試：11/11 pass（`tests/test_check_signature_status.py`）。
- 注意：`_load_explorer()` 的真實載入路徑需在主程式環境（含 signature-audit 安裝）中實測；本輪測試以 mock 驗證邏輯。

## BT-A4 批次 OCR 輸出格式選擇：2026-11-30

- `service.py` 擴充 `run_ocr(paths, output_dir, cancel, fmt='pdf')`，新增四種輸出格式（預設 pdf 完全維持既有行為）：
  - `fmt='pdf'`：複製 OCR 後 PDF（原邏輯不變）。
  - `fmt='txt'` / `'docx'` / `'xlsx'`：以 PyMuPDF 從 OCR 後 PDF 提取逐頁文字層，組裝為純文字（每頁 `=== 第 N 頁 ===` 分隔）、DOCX（python-docx，每頁 heading + 段落）或 XLSX（openpyxl，單 sheet 'OCR'，欄位 頁/文字，長頁按 30,000 字分塊避開 Excel 儲存格上限）。
  - 非 PDF 格式先以 O_EXCL 佔位檢查檔名可用（防覆寫、`_N` 遞增），再刪除佔位讓 export 函數直接寫入，避免 Windows 檔案鎖定（WinError 32）；失敗時清理目標檔。
- 新增純組裝層函數（可獨立測試、不依賴主程式）：
  - `extract_page_texts(pdf_path, extractor=None)`：PyMuPDF 逐頁 `get_text()`；`extractor` 可注入供測試 mock。
  - `export_ocr_txt(pages_text, output_path)` / `export_ocr_docx(...)` / `export_ocr_xlsx(...)`：各自寫入對應格式並回傳路徑。
  - `OCR_FORMATS = ('pdf', 'docx', 'xlsx', 'txt')`；非法 fmt 拋 ValueError（含可選格式提示）。
- 測試：`tests/test_ocr_formats.py` **14/14 pass**（TXT/DOCX/XLSX 各產出有效檔案且內容讀回、PDF byte copy 維持既有行為、不覆寫既有輸出遞增 `_2`、非法格式拒絕、開始前取消回傳空、進度回報）；全外掛 **25/25 pass**（含 BT-A5 11 項無回歸）。
- 已同步至安裝目錄 `D:\ViberCoding\PDFQuickSign\plugins\batch-tools\service.py`（同步前確認安裝版為舊版、無獨立修改）；主程式 `test_new_feature_plugins.py` 2/2 pass。
- 限制：文字提取取決於 OCR 後 PDF 的文字層品質（掃描頁辨識結果）；DOCX/XLSX 為純文字重組，不保留原 PDF 版面座標。plugin.py UI 的格式選擇下拉尚未加入（service 層已就緒）。


## BT-A2 批次加水印：2026-11-30

- service.py 新增（純 PyMuPDF，輸出新檔不覆寫原檔、合作式取消、逐檔進度）：
  - WATERMARK_POSITIONS：九宮格位置常數（top/middle/bottom × left/center/right）。
  - _watermark_point(rect, position, w, h)：依頁面尺寸與九宮格計算錨點。
  - watermark_text_page(doc, page_index, text, font_size=24, position='center', opacity=0.3, angle=45)：單頁文字水印；旋轉以 morph 矩陣繞文字中心點（避免旋轉後超出頁面被裁切）；stroke_opacity/fill_opacity 控制透明度。
  - watermark_image_page(doc, page_index, image_path, scale=0.5, position='center', opacity=0.3)：單頁圖片水印（PNG/JPEG），lpha=1-opacity 控制透明。
  - pply_watermark(paths, output_dir, cancel, kind='text'|'image', ...)：批次入口，輸出 <stem>_WM[_N].pdf（O_EXCL 不覆寫）；加密 PDF、缺檔逐檔記錄為失敗。
- pymupdf 1.28.2 API 注意：insert_text 用 stroke_opacity/fill_opacity（無 opacity 參數）、
otate 僅接受 0/90/180/270（任意角度用 morph）；insert_image 用 lpha（1=完全透明）。
- 測試：	ests/test_watermark.py **19/19 pass**（文字/圖片水印頁數不變、可開啟、含水印內容、九宮格位置、旋轉不裁切、透明度/字型大小/縮放參數驗證、批次兩檔、原檔 SHA-256 不變、不覆寫遞增 _2、取消、進度、加密 PDF 記錄失敗）；全外掛 **44/44 pass**（含 BT-A4/A5 無回歸）。
- 已同步至安裝目錄 D:\ViberCoding\PDFQuickSign\plugins\batch-tools\service.py（同步前確認安裝版為舊版、無獨立修改）；主程式 	est_new_feature_plugins.py 2/2 pass。
- 限制：base14 字型（Helvetica）無法渲染 CJK，中文水印文字會顯示為方塊——需 CID 字型支援（後續項目）；圖片水印僅單一 PNG/JPEG、無重複平鋪模式。plugin.py UI 的加水印表單尚未加入（service API 已就緒）。
# Runtime 遷移（2026-12-01）

## 模式判定：`bundled`

BatchTools 使用第三方純 Python 套件（pymupdf/fitz、python-docx、openpyxl），無法以 `host` 模式運行。已遷移至 `bundled` 模式：

- `runtime/python` 包含：pymupdf 2.2 (fitz)、python-docx 1.2.0 (docx)、openpyxl 3.1.5、lxml 6.2.1、et_xmlfile 2.0.0、typing_extensions 4.16.0
- `plugin.json`：`runtime.mode = "bundled"`，`python_paths = ["runtime/python"]`，`integrity = "runtime.sha256"`
- `requires_capabilities = ["runtime.integrity", "runtime.bundled"]`
- `runtime.sha256` 涵蓋 1,102 個檔案（Build_Plugin_Runtime.ps1 產生）

## OCR engine 注入式改造

`run_ocr()` 新增 `ocr_engine=None` 參數：

- 當宿主注入 `ocr_engine(source_path)` 可呼叫物件時，使用該引擎（回傳含 `.current`、`.ocr(language)`、`.close()` 的物件）。
- 未注入時嘗試 `from document_workspace import Workspace`（宿主私有模組），若不可用則拋出明確 RuntimeError。
- **已移除** module-level 硬編碼 `from document_workspace import Workspace`，改為 lazy import + 注入式設計。

### 缺失：宿主正式 OCR 服務契約

目前宿主無正式 OCR 服務 API（`services.local` / `services.async` 皆未登記 OCR provider）。建議宿主補充：

```
invoke_service('ocr_provider.recognize', 'recognize', {
    "source": "<pdf_path>",
    "language": "chi_tra+eng"
}) -> {
    "ocr_pdf": "<output_pdf_path>",   # 含文字層的 PDF
    "pages_recognized": <int>
}
```

BatchTools `run_ocr` 可透過 `ocr_engine` 參數接收此服務包裝，無需直接依賴 `document_workspace.Workspace`。

## 測試

- 全外掛 **44/44 pass**（pytest，Python 3.14.6）
- `tests/conftest.py`：將 `runtime/python` 加入 sys.path 供測試匯入 bundled 套件
- `tests/test_ocr_formats.py`：改用注入式 `_mock_engine()` helper，不再 mock `document_workspace` module

## 同步

- 已同步至 `D:\ViberCoding\PDFQuickSign\plugins\batch-tools\`（robocopy + SHA-256 SYNCED）

