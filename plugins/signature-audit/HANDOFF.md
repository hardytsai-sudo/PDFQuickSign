# 簽章狀態盤點外掛交接

- 狀態：既有 `pdf_signature_explorer.py` 實作已移到此處的 `explorer.py`，安裝版位於 `D:\ViberCoding\PDFQuickSign\plugins\signature-audit`；主程式原路徑保留相容入口。使用既有資料夾掃描及 CSV 報告，不變更待查文件。
- 測試：`tests/test_feature_providers.py` 驗證未簽署 PDF 的唯讀盤點；既有簽章核驗與稽核測試另行執行。存在簽章資料不代表密碼學有效、憑證可信或 Adobe 已信任。
- 缺失／下一步：目前仍使用既有獨立盤點視窗；需協調宿主提供同工作區入口、完整證據鏈與批次結果介面。不得因外掛化降低驗章規則。

## 2026-11-28 自主盤點

- 安裝版 load/close 驗證通過（command_only，close/can_close 正常）。
- 開發版 plugin.py 與安裝版 byte-identical；plugin.json 版本一致（0.1.0）。
- 主程式核心測試套件 32/32 pass。已知環境限制：Tk/Tcl 批次測試間歇性污染（見 `D:\ViberCoding\PDFQuickSign\BLOCKED_ITEMS.md`），已加 `tests/conftest.py` 降低發生率。

## SA-A1 批次盤點結果彙總介面：2026-11-30

- 新增 `service.py`（純邏輯層，無 UI）：
  - `scan_folder(folder, recursive, cancel, inspect_fn)`：掃描資料夾，複用 `explorer.inspect_file`（唯讀），支援合作式取消與進度回報；上限沿用 explorer.MAX_SCAN。
  - `summarize(results)`：彙總統計（total/signed/unsigned/needs_review/errors/total_signatures）。
  - `filter_rows(results, mode, search)`：狀態篩選 + 關鍵字搜尋。
  - `export_csv(results, output_path)`：CSV 匯出，含公式注入防護（與 explorer.write_csv 相同規則）。
- `plugin.py` 改為 UI 型工作頁（workspace mode）：資料夾選擇 + Treeview 彙總表（檔名/狀態/簽署人/時間/筆數/驗證）+ 統計列 + 搜尋/篩選列 + CSV 匯出。複用 service 層，不重複實作稽核邏輯。
- `plugin.json` 升級至 0.2.0，新增 `"commands": [{"id":"summary","label":"批次盤點彙總","group":"document","mode":"workspace"}]`。
- 測試：`tests/test_summary_service.py` 14/14 pass（scan_folder 含取消/進度/唯讀驗證、summarize、filter_rows、export_csv 含注入防護）。
- 注意：此工作頁與既有獨立盤點視窗（SignatureExplorer）並存；工作頁為外掛框架內的入口，獨立視窗仍由主程式 `invoke_tool('signature_inventory')` 啟動。未變更任何驗章規則。

## SA-A2 簽章狀態圖示 API：2026-11-30

- 新增 `service.status_code(path, inspect_fn=None)`：回傳四態狀態碼，供主程式文件列表顯示圖示。
- 四態契約（`STATUS_CODES` dict，值為 `(icon_hint, description)` tuple）：
  - `unsigned`：檔案存在且無簽章資料。
  - `signed`：含簽章字典/憑證（不宣稱密碼學有效或憑證可信）。
  - `problem`：損毀、讀取異常等需人工處理；路徑不存在（檔案缺失）亦歸此態。
  - `unverifiable`：加密、無權限等存在但無法驗證狀態。
- `inspect_fn` 參數供測試注入 mock；預設走 `_load_explorer()` 動態載入 `explorer.inspect_file`（唯讀）。
- 測試：`tests/test_status_code.py` 6/6 pass（四態各一 + missing file + STATUS_CODES 結構完整性）；全外掛 20/20 pass。
- 已同步至安裝目錄 `D:\ViberCoding\PDFQuickSign\plugins\signature-audit\service.py`。
- 注意：此 API 僅供主程式整合呼叫（跨外掛介面），SignatureAudit 自身 UI 不使用；主程式端圖示繪製與列表整合屬主程式工作，本輪未實作。

## SA-A3 長期有效性（LTV）檢查：2026-11-30

- 新增 `service.check_ltv(details, cms_reader=None)`：偵測簽章是否嵌入撤銷資訊（CRL/OCSP）與可信時間戳，輸出三態。
- 三態契約（`LTV_LABELS` dict）：
  - `long_term`（可長期驗證）：至少一筆簽章同時嵌入撤銷資訊＋可信時間戳。
  - `external`（需外部資源 CRL/OCSP/TSA）：已解析 CMS 但未嵌入完整 LTV；**不代表簽章無效，僅標註限制**。
  - `unknown`（無法判斷）：無簽章、或無法解析 CMS 結構。
- `cms_reader(field)` 注入式介面：回傳 `{parsed, has_crl, has_ocsp, has_trusted_timestamp}`；預設 `_default_cms_reader` 為 best-effort（目前 explorer 欄位未附 CMS 屬性時回 parsed=False → unknown，絕不假裝偵測到 LTV）。
- `plugin.py` 彙總表新增「LTV」欄位：掃描完成後對每份已簽文件呼叫 check_ltv 顯示三態標籤。
- 測試：`tests/test_ltv.py` 12/12 pass（三態各情境、混合欄位、部分解析、不宣稱無效）；全外掛 32/32 pass。
- 已同步至安裝目錄。主程式端 CMS 屬性解析（pyHanko/簽章元件層）屬後續整合工作，本輪以注入式介面＋mock 驗證邏輯。


## SA-B1 自我簽章／不受信任憑證警示：2026-11-30

- `service.py` 新增（純邏輯層，僅讀取 explorer.inspect_file 的 details，不修改檔案、不自動加入任何信任清單）：
  - 警示碼常數：`WARN_SELF_SIGNED='self_signed'`（自簽憑證）、`WARN_UNTRUSTED_CA='untrusted_ca'`（發證 CA 不在信任清單）、`WARN_NO_CERT='no_cert'`（有簽章但無憑證資料）；`SA_B1_LABELS` 為對照的繁中警示文字。
  - `_default_cert_reader(field)`：從簽章欄位的 `cert`/`certificate` 鍵提取 subject/issuer（支援 dict 或具 .subject/.issuer/.native 物件），回傳 `{'has_cert','subject','issuer'}`；永不拋錯。
  - `check_certificate_trust(details, cert_reader=None, trusted_cas=None)`：逐欄位偵測——無憑證資料 → WARN_NO_CERT；subject == issuer（非空）→ WARN_SELF_SIGNED；issuer 不在 trusted_cas（大小寫不敏感）→ WARN_UNTRUSTED_CA（自簽已標記者不重複計）。回傳警示 dict 清單 `{'index','name','code','label'}`。trusted_cas 為 None/空時保守視為無可信 CA。
  - `format_trust_warnings(warnings)`：渲染為「⚠ …」逐行文字（空清單回傳 ''）。
- 設計原則：僅為**建議性警示**——不宣稱簽章無效、不判定撤銷、不修改信任儲存；UI 端以警示列呈現，需人工確認。
- 測試：`tests/test_cert_trust.py` **14/14 pass**（自簽警示、未知 CA 警示、可信 CA 無警示、無憑證資料 WARN_NO_CERT、空清單、混合情境、label 不含「撤銷」斷言、format 各情境）；全外掛 **46/46 pass**（含 SA-A1/A2/A3 無回歸）。
- 已同步至安裝目錄 `D:\ViberCoding\PDFQuickSign\plugins\signature-audit\service.py`（同步前確認安裝版為舊版、無獨立修改）；主程式 `test_new_feature_plugins.py` 2/2 pass。
- 限制：預設 cert_reader 僅讀取 explorer details 中已載入的憑證欄位；若 pyHanko/signing_gateway 未提供 subject/issuer，該欄位歸為 WARN_NO_CERT（保守）。plugin.py UI 的警示列整合尚未加入（service API 已就緒）。
# Runtime 遷移（2026-12-01）

目前為 `host` 過渡版。應優先使用正式簽章驗證 API；新增的私人純 Python 解析套件改用 `bundled`，不可直接匯入主程式私有模組。

