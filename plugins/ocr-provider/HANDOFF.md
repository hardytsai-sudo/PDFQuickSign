# OCR 外掛交接

- 狀態：初版已安裝到 `D:\ViberCoding\PDFQuickSign\plugins\ocr-provider`。`gateway.py` 已自主程式抽出，主程式保留相容入口 `ai_ocr_gateway.py`；`plugin.py` 是不新增分頁的既有 OCR 工作流程入口。本機繁中／英文辨識、進度、PDF 文字層與輸出仍由主程式管理。
- AI PC：MinerU 可做版面輔助，本機 Tesseract 提供細部文字；這不是以 MinerU 文字取代整份 PDF 文字層。PaddleOCR 客戶端已預留，最近實測 Gateway 該路由回 404，未完成實機驗收。不可把兩者標成均可用。
- 測試：`tests/test_ai_ocr_gateway.py`、`test_ai_ocr_workflow.py`、`test_ocr_local_real.py`、`test_ocr_chat_workflow.py`；個別測試需在主程式建置環境執行。簽呈實測過原頁外觀與版面區域，並不代表所有表格可逐儲存格編輯。
- 缺失／下一步：協調 AI PC 提供可用 PaddleOCR 路由與實測結構；取得行、字或儲存格的可信座標及閱讀順序，再對照原頁驗證中文、表格、刪改與翻譯。圖片型與複雜背景尚未保證可原位修改。注意文件傳到 AI PC 前須由使用者選擇相應模式。
- 相依：`pymupdf`、本機 `assets/tessdata`、`document_workspace`；不能將 provider 刪除後仍宣稱 AI PC OCR 可用。
- 2026-11-28 盤點：discover/load/close 驗證通過（command-only 入口，close/can_close 正常）。主程式核心測試 32/32 pass。已知環境限制見 `BLOCKED_ITEMS.md`（Tcl/Tk 批次測試污染為 Python 3.14 + Tk 8.6.15 Windows 環境限制，conftest.py 已加入路徑鎖定與 autouse fixture 降低發生率）。
# Runtime 遷移（2026-12-01）

目前為 `host` 過渡版；正式版須改為獨立 Worker，自帶 OCR 引擎、語言包及原生依賴。

