# OfficeViewer 外掛交接

- 現況：本資料夾為開發專案，已補上符合宿主 API v1 的 `plugin.json`（id=office-viewer, version=0.1.0）與 `plugin.py` 入口（UI 型 Plugin，含 open_file/export_pdf/can_close/close）。betteroffice 渲染依賴尚未在主程式 EXE 驗收，因此不能視為已安裝或可獨立交付。
- 測試：18/18 tests pass（betteroffice renderer + ReportLab PDF conversion + Tkinter preview）。
- 下一步：核對 Windows x64、Python ABI、字型及完整可分發依賴；分別實測 DOCX／XLSX／PPTX 真實預覽與 PDF 轉換。主程式宿主 API 見 `D:\ViberCoding\PDFQuickSign\PLUGIN_API.md`。
- 限制：此專案提案描述近似預覽，不等同 Office 原生編輯或數位簽章。不得聲稱目前已在乾淨 Windows、無 Office 的條件下完整通過。

## 本輪盤點：2026-11-28

- 入口已建立並驗證：`plugin.json`（id=office-viewer, v0.1.0）+ `plugin.py`（UI 型 Plugin，含 open_file/export_pdf/can_close/close）。
- 開發版 18/18 tests pass（betteroffice renderer + ReportLab PDF conversion + Tkinter preview）。
- 9 外掛 load/close 檢查：OK（UI 型）。
- 注意：OfficeViewer 無對應安裝目錄（尚未安裝到主程式 plugins/），betteroffice 渲染依賴尚未在主程式 EXE 驗收。
- 開發入口使用 `from office...` 頂層匯入；若未來要安裝到主程式，需改成相對匯入或確認宿主 sys.path 機制。
- 主程式打包環境目前找不到 `betteroffice` 和 `reportlab`；需宣告 `requires_modules` 做事前診斷，並提供可分發的完整依賴。
# Runtime 遷移（2026-12-01）

目前為 `host` 過渡版，尚未具備高相容依賴封裝。Office 解析器、原生 DLL 及其授權檔必須封裝為獨立 Worker，並在無 Python／無 Office 的乾淨 Windows x64 驗證。

