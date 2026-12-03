# 簽署文件整合管理外掛交接

- 狀態：初版已安裝到 `D:\ViberCoding\PDFQuickSign\plugins\signature-management`。在主工作區整合既有簽章狀態盤點、稽核證據檢查、平行會簽合併入口，並提供單檔 SHA-256 計算及預期值核對。讀檔時檔案發生變更會拒絕結果；不修改原檔。
- 重要區分：雜湊相符只表示位元組一致，不能證明簽署者、憑證信任或完整會簽。既有平行會簽及稽核功能的實際規則與測試仍由主程式／簽章元件決定，不代表所有企業流程已完成。
- 測試：`tests/test_signature_management_plugin.py`；主程式既有 `test_parallel_merge.py`、`test_audit_evidence.py`、`test_adobe_signature.py` 需按環境分別驗證。
- 缺失／下一步：尚無文件版本清冊、版本關聯與保留政策、待會簽人名單、發出／回收追蹤、收回件逐一比較及完整可視化有效性報告。應與主程式簽章核心建立版本化契約；對每份回收件分別驗證原稿雜湊、簽署人、簽名完整性、信任鏈、撤銷狀態與合併規則，無法驗證時顯示未驗證，不自動寄信或覆寫已簽文件。
- 2026-11-28 自主盤點：plugin.py / service.py 開發版與安裝版 byte-identical；plugin.json 版本 0.1.0 兩邊一致；discover/load/close 驗證通過（UI 型，can_close=True）；核心測試 `test_signature_management_plugin.py` 通過。主程式批次測試存在 Tk/Tcl 環境限制（見 `BLOCKED_ITEMS.md`），不影響本外掛功能。

## SM-A1 可視化有效性報告：2026-11-30

- 最後檢查日期：2026-11-30。
- 修改檔案：
  - `service.py`：新增 `build_validity_report(info)`（接受 signature-audit `explorer.inspect_file` 結果 dict，轉為逐簽章狀態卡資料）與 `format_card(card)`（渲染單張卡片文字）。
    - 契約：每張卡含 signer / signed_at / integrity / trust_chain / revocation / verified；**verified 恆為 False**——本外掛不做信任鏈、撤銷或密碼學驗證，絕不偽造「已驗證」。
    - 加密／損毀／讀取異常／不是檔案 → `flagged=True` + note。
    - 未簽署 → 單張卡（integrity=未簽署）；有 count 但無 details → 單張彙總卡。
  - `plugin.py`：新增「有效性報告」工作頁區塊——選檔後背景執行 inspect_file（複用 signature-audit explorer，唯讀），以 Treeview 顯示逐簽章狀態卡；未驗證項以灰色標註「未驗證」而非隱藏；flagged 文件顯示警示列。
- 測試：`tests/test_validity_report.py` 10/10 pass（含 test_never_claims_verified：即使輸入 verification 寫「已驗證」也必須降級為未驗證）。
- 限制：完整性／信任鏈／撤銷狀態皆標註「未驗證／未檢查」，需以 Adobe 或簽章查驗工具確認；本外掛不重新實作驗證邏輯。

## SM-A2 回收件比對原稿：2026-11-30

- 最後檢查日期：2026-11-30。
- 修改檔案：
  - `service.py`：新增 `_load_document_compare_service()`（動態載入 document-compare service，含 `PDFQUICKSIGN_PLUGIN_DIR` 環境變數候選路徑）與 `compare_returned(original_path, returned_path, cancel, compare_fn=None)`。
    - 契約：複用 document-compare `compare(left, right, cancel, stats=...)`（唯讀），不重新實作比較邏輯；回傳 dict 含 original / returned / cancelled / report / flagged / note / similarity_pct / pages_changed / total_pages。
    - 偵測到差異（pages_changed > 0）→ `flagged=True` + note「簽後疑似改動，需人工確認」（不宣稱篡改為事實）。
    - 取消 → `cancelled=True`、report=None；compare() 例外（加密/路徑無效）直接拋出。
  - `plugin.py`：新增「回收件比對原稿（SM-A2）」工作頁區塊——原稿 + 回收件選檔、背景執行 compare_returned、結果區顯示警示列（紅色）與統計列 + diff 報告；close() 同時取消 cmp_job。
- 測試：`tests/test_compare_returned.py` 6/6 pass（無差異不標註、有差異標註警示、取消回傳 None、stats 填值、錯誤傳播）。
- 限制：文字層比對（與 document-compare 相同），掃描頁需先 OCR；「疑似改動」僅為提示，最終判定需人工確認。


## SM-B1 保留政策／歸檔標記：2026-11-30

- `service.py` 新增檔案級保留標記層（純本機 JSON 記錄，**絕不改動 PDF 本身**）：
  - `RETAIN_ACTIVE`/`RETAIN_ARCHIVE_READY`/`RETAIN_ARCHIVED`：三態代碼；`RETENTION_LABELS` 對照「保留中/可歸檔/已歸檔」。
  - `_load_records(record_file=None)`：讀取 JSON 記錄（{path: {'state','note','updated_at'}}）；檔案不存在或損毀皆回傳 {}（不拋錯，UI 可重新標記）。
  - `_save_records(records, record_file=None)`：tmp + rename 原子寫入。
  - `mark_retention(file_path, state, note="", record_file=None)`：設定單一檔案的保留狀態；未知狀態/空路徑拋 ValueError；備註截斷至 500 字；回傳該筆記錄 dict（含 updated_at 時間戳）。
  - `unmark_retention(file_path, record_file=None)`：移除標記，回傳 True/False。
  - `list_retention(state=None, search="", record_file=None)`：清單檢視——可依狀態代碼與關鍵字（路徑+備註、大小寫不敏感）篩選；依 updated_at 降序排列（同秒以路徑排序確保穩定）。
  - `export_retention_csv(rows, output_path)`：匯出 CSV（utf-8-sig BOM，Excel 可直接開啟）——O_EXCL **不覆寫**，目標已存在拋 FileExistsError；空清單僅寫入標頭列。
  - `format_retention_row(row)`：單列渲染「狀態｜路徑｜備註｜時間」。
- 語意：純行政記錄（保留政策追蹤），不涉及任何簽章驗證或 PDF 內容改動；JSON 損毀時保守視為空記錄而非拋錯中斷。
- 測試：`tests/test_retention.py` **39/39 pass**（標記持久化 JSON 讀回、三態、未知狀態/空路徑拋錯、備註截斷、覆寫既有標記、PDF 位元組不變驗證、unmark 兩路徑、清單全量/state/search/大小寫不敏感/排序、CSV 建立/既有檔案 FileExistsError/空路徑/空清單僅標頭、format 有無備註）；全外掛 **39/39 pass**（含 SM-A1/A2/file_hash 無回歸）。
- 已同步至安裝目錄 `D:\ViberCoding\PDFQuickSign\plugins\signature-management\service.py`（同步前確認安裝版為舊版、無獨立修改）；主程式 `test_new_feature_plugins.py` 2/2 pass。
- 限制：記錄以檔案路徑字串為鍵，檔案移動/改名後標記不會自動跟隨（UI 端可提示重新標記）；預設記錄檔位於外掛目錄 `retention_records.json`，多使用者環境須各自指定 record_file。plugin.py UI 的標記表單與清單頁尚未加入（service API 已就緒）。
# Runtime 遷移（2026-12-01）

目前為 `host` 過渡版。只可依賴簽署核心正式 API；額外報告套件放入 `bundled` runtime，且不得修改或覆寫已簽署原件。

