# 翻譯外掛交接

- 2026-11-28 分工：OpenCode 負責外掛本身；Codex 負責主程式與框架。宿主的 `host.invoke_tool('translate')` 改由語言選單選擇，不再要求手動輸入。主程式工具列、文件工具及此外掛入口共用現有翻譯流程。宿主端的改動及測試記錄見主程式 `tests/test_translation_toolbar.py`。

- 狀態：初版已安裝到 `D:\ViberCoding\PDFQuickSign\plugins\translation-provider`。`service.py` 負責既有翻譯工作提交；原工具列、等待畫面、文件版本與輸出驗證仍在主程式。外掛入口為單次動作，不建立外掛資料分頁。
- 測試：`tests/test_feature_providers.py`、`test_translation_toolbar.py`、`test_plugin_services_gui.py`。提交與路徑有模擬傳輸測試；不要把模擬測試稱作 AI PC 實機通過。
- 已知問題：翻譯後端曾將一頁輸出為兩頁並拒絕交付；測試文件也曾逾時，尚未確認根因或完成修復。不得關閉頁數／內容保真檢查來假稱成功。
- 下一步：確認 Gateway／翻譯服務實際原始碼及版本；測試繁中、OCR 表格、長譯文、取消、批次與原頁尺寸；需要時由後端修正排版，再做真實端對端驗收。

## 自主盤點：2026-11-28

- 盤點結果：`discover_plugins` 正常（id=translation-provider, v0.1.0）；load/close 驗證通過（command_only=True）。
- 同步狀態：開發版 plugin.py / service.py 與安裝版 byte-identical；plugin.json 版本一致（0.1.0）。
- 測試：`tests/test_feature_providers.py`、`test_translation_toolbar.py` 批次執行通過。
- 環境限制：主程式 `tests/conftest.py` 已加入 Tcl/Tk library path 鎖定，緩解 Python 3.14 + Tk 8.6.15 Windows 批次測試污染（間歇性殘留，見主程式 BLOCKED_ITEMS.md）。

## TR-A1 術語表／詞彙表：2026-11-30

- 最後檢查日期：2026-11-30。
- 修改檔案：
  - `service.py`：重寫為術語表資料層（host.read_settings/write_settings 抽象）：
    - `load_glossary(host)` / `save_glossary(host, terms)`：經宿主設定讀寫，保留其他鍵。
    - `validate_entry(entry)`：回傳 None 或錯誤訊息（原詞/譯詞皆須為非空字串）。
    - `add_entry(host, entry)`：重複原詞拒絕；`remove_entry(host, index)` / `update_entry(host, index, entry)`：索引越界拒絕。
    - `find_entry(host, source)`：回傳索引或 None。
    - `build_submit_fields(name, source, target, mode, bilingual, glossary=None)`：提交欄位；glossary 非空時以 JSON 字串帶入 `fields['glossary']`（空清單省略）。
  - `plugin.py`：由 command_only 改為 UI 型工作頁——術語表 Treeview（原詞/譯詞）+ 新增/刪除/修改 + 說明「提交翻譯時隨請求帶入」。
  - `plugin.json`：升級 0.2.0，宣告 workspace 命令 `glossary`。
- 測試：`tests/test_glossary.py` 20/20 pass（載入/儲存/驗證/CRUD/提交欄位含 glossary JSON）。
- 限制：術語表為本機明文設定；後端是否實際套用譯詞取決於翻譯服務，本外掛只負責帶入參數。既有 `submit()` 流程未變更（主程式工具列仍走原路徑）。

## TR-A2 雙語對照輸出：2026-11-30

- `service.py` 新增純邏輯層（不依賴後端實際能力，供主程式/外掛 UI 呼叫）：
  - `supports_bilingual(backend_info)`：能力偵測——接受 `'bilingual'` flag 或 `'features'`/`'capabilities'` list 含 `'bilingual'`（大小寫不敏感）；未知/非 dict 保守回傳 False，UI 應顯示 `BILINGUAL_UNSUPPORTED_MESSAGE`（「此文件不支援雙語輸出」）而非假裝可用。
  - `build_bilingual_pairs(source_blocks, translated_blocks)`：逐塊對齊原文/譯文為 `[{'source','target'}]`；字串輸入視為單一區塊；一側缺塊補空字串（1:1 版面，不靜默丟棄）。
  - `format_bilingual_text(pairs, layout)`：純文字預覽——`side_by_side` 每行「原文 | 譯文」、`stacked` 原文行後接譯文行。
  - `export_bilingual_html(pairs, output_path, source_name='', target_lang='', layout='side_by_side')`：standalone HTML 對照報告——並排兩欄 table 或上下堆疊區塊；HTML escape；無外部相依。
- 既有 `build_submit_fields(...)` 的 `bilingual`/`order` 欄位不變（後端雙語模式參數已存在）；本輪補齊「後端不支援時的明確提示」與「對照報告組裝」兩層。
- 測試：`tests/test_bilingual.py` 15/15 pass（能力偵測各情境、區塊對齊/缺塊補空/字串輸入、HTML 並排與上下兩種版面、escape、不支援訊息）；全外掛 **35/35 pass**（含 TR-A1 20 項無回歸）。
- 已同步至安裝目錄 `D:\ViberCoding\PDFQuickSign\plugins\translation-provider\service.py`（同步前確認安裝版為舊版、無獨立修改）；主程式 2/2 pass。
- 限制：對照報告以文字區塊呈現，非 PDF 版面保留式並排（真正的版面重組需後端支援 block 座標回傳）；PDF 輸出雙語仍由既有後端 `bilingual` 參數負責，本輪未實測真實翻譯後端。

## TR-A3 掃描件 OCR 後翻譯：2026-11-30

- `service.py` 新增純編排層（主程式 OCR/翻譯流程可注入，本層不執行 Tesseract）：
  - `detect_scanned_pages(page_texts)`：逐頁文字清單 → 無文字層頁的 1-based 頁碼；空白視為掃描頁。僅報告文字層缺失，不宣稱 OCR 必然成功。
  - `prepare_translation(pdf_path, target_lang, ocr_fn=None, page_text_fn=None, include_scanned=False)`：偵測掃描頁 → `include_scanned=True` 且有掃描頁時先呼叫注入的 `ocr_fn`（回傳 OCR 後副本路徑）再提交；無掃描頁或 `include_scanned=False` 不觸發 OCR。回傳 `{path, ocr_applied, scanned_pages, total_pages}`。`ocr_fn` 缺失但有掃描頁時拋明確錯誤（UI 可提示「含掃描頁需先執行 OCR」）。
  - `format_ocr_note(result)`：工作頁明示語——OCR 已執行時顯示「已先執行 OCR 再提交翻譯（掃描頁：N、M）」，未執行時為空字串。
- 既有 `submit()`/`build_submit_fields()` 流程不變；本輪補齊「提交前的掃描頁偵測與 OCR 編排」層。
- 測試：`tests/test_ocr_translate.py` **17/17 pass**（混合/全數位/全掃描/空白頁偵測、OCR 觸發與不觸發路徑、OCR 失敗阻擋提交、無頁面拒絕、真實圖片型 PDF 偵測與文字型 PDF 負例）；全外掛 **52/52 pass**（含 TR-A1 20 + TR-A2 15 項無回歸）。
- 已同步至安裝目錄 `D:\ViberCoding\PDFQuickSign\plugins\translation-provider\service.py`（同步前確認安裝版為舊版、無獨立修改）；主程式 4/4 pass。
- 限制：OCR 實際執行由主程式 Tesseract 流程負責（`ocr_fn` 注入點）；「含掃描頁」UI 選項與提交串接屬主程式端後續工作（service API 已就緒）。
# Runtime 遷移（2026-12-01）

目前為 `host` 過渡版；仍由宿主翻譯流程代理。純 HTTP 客戶端可遷移為 `bundled`，含 Office 排版、原生轉換或模型則使用 Worker；私人依賴必須隨外掛安裝並驗證。

