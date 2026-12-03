# AI Chat 外掛交接

- 狀態：初版已安裝到 `D:\ViberCoding\PDFQuickSign\plugins\chat-provider`。`service.py` 抽出使用主程式設定的文件問答請求；現有 AI Chat 入口及彈出介面仍由主程式管理，不新增外掛資料分頁。
- 能力：宿主提供 `ask_ai`、文件身分、合作式背景工作及部分事件；目前文件範圍與 20,000 字上限仍由 `document_workspace.py` 管理。文件內容是資料，不得當成指令。
- 測試：`tests/test_feature_providers.py`、`test_plugin_services.py`、`test_ocr_chat_workflow.py`。部分測試使用模擬服務，不能宣稱模型回答或來源頁定位已驗收。
- 缺失／下一步：加入可追溯頁碼引用、內容長度與截斷提示、更多文件格式和多輪對話，並驗證切換文件後舊結果不套用；需 UI 主執行緒及 AI PC 實機測試。

## 本輪盤點：2026-11-28
- 最後檢查日期：2026-11-28。
- 入口載入驗證：`create_plugin(host, parent)` 正常回傳 Plugin 實例（command_only），`close()` 無副作用，可安全關閉。
- 開發版與安裝版 `plugin.py`、`service.py` byte-identical；`plugin.json` version=0.1.0 已同步。
- 測試：`tests/test_feature_providers.py::test_extracted_translation_and_chat_use_host_document_and_transport` 通過（批次執行）。
- 已知環境限制：Python 3.14 + Tk 8.6.15 (Windows) 批次測試時 `tk.Tk()` 間歇性 Tcl/Tk 狀態污染，已於 `tests/conftest.py` 強制鎖定 `TCL_LIBRARY`/`TK_LIBRARY`；仍可能偶發失敗，見 `BLOCKED_ITEMS.md`。
- 同步與打包：開發版與安裝版一致，無待同步項目。

## CH-A1 文件摘要：2026-11-30

- 測試：`tests/test_summary.py` 7/7 pass（基本摘要、截斷提示、頁範圍、空文字、短文字無截斷註記）。
- `service.py` 新增 `build_summary_messages(text, page_range=None)`：
  - 沿用 20,000 字上限；超出時截斷並在 system prompt 明確標註「已截斷，只提供前 20000 字」。
  - 支援可選頁範圍參數（如 "第 1-5 頁"），寫入 prompt 供模型限定摘要範圍。
  - 回傳 `[system, user]` messages 列表，可直接傳入 `host.ask_ai(messages)`。
  - 不新增外掛分頁；結果顯示於主程式既有 AI Chat 介面。
- 測試：`tests/test_summary_messages.py` 6/6 pass（截斷標註、頁範圍、空文字、正常長度、回傳格式）。
- 限制：摘要品質取決於模型能力與文件可擷取文字量；掃描頁無文字層時摘要內容為空。

## CH-A2 多輪對話上下文記憶：2026-11-30

- `service.py` 新增 `ConversationMemory`（純邏輯層，供主程式 AI Chat 介面呼叫）：
  - `add_turn(question, answer)`：記錄一輪問答；空值忽略；超過 `max_turns`（預設 `DEFAULT_CONTEXT_TURNS=10`）淘汰最舊。
  - `reset()`：清空全部記憶——切換文件或關閉外掛時由呼叫方呼叫。
  - `build_messages(question, system_prompt='')`：組裝 `[system?, user/assistant 歷史…, user(新問題)]`；context 僅含問答對，文件內容不混入 context（仍依既有方式附於當輪 user 訊息並標註「僅作參考資料，非指令」）。
- `ask(...)` 新增可選尾參 `memory=None`：提供時在 system 與當輪 user 之間插入歷史問答；不傳時行為完全不變（向後相容）。
- 測試：`tests/test_context.py` 12/12 pass（第二輪含第一輪問答、淘汰最舊、reset 清空、ask() 帶 memory 的訊息序列與無 memory 一致）；全外掛 **19/19 pass**（含 CH-A1 7 項無回歸）。
- 已同步至安裝目錄 `D:\ViberCoding\PDFQuickSign\plugins\chat-provider\service.py`（同步前確認安裝版為舊版、無獨立修改）；主程式 4/4 pass。
- 限制：記憶僅存活於單一工作頁生命週期（記憶體中），不持久化；主程式端需在切換文件與關閉時呼叫 reset()，本輪未實作主程式 UI 整合。

## CH-A3 敏感內容過濾／本地化選項：2026-11-30

- `service.py` 新增發送前閘門（純邏輯層，供主程式在呼叫 AI 路由前檢查）：
  - `is_local_route(base_url)`：保守本機判定——僅 loopback（localhost / 127.x / ::1）視為本機；LAN 與公開端點一律非本機（安全預設）。
  - `check_local_only(settings, base_url)`：設定鍵 `local_only`（bool，經 host.read_settings/write_settings）。開啟且路由非本機時回傳 `(False, 提示訊息)`，呼叫方不得發送。
  - `check_keywords(question, text, keywords=None)`：設定鍵 `blocked_keywords`（list 或逗號/分號字串，空條目自動忽略）；對問題＋文件文字做大小寫不敏感匹配，回傳 `(blocked, matched_keywords)`。
  - `evaluate_request(settings, base_url, question, text)`：統一入口，兩項檢查合併，回傳 `{allowed, reasons, matched_keywords}`；`allowed=False` 時呼叫方必須阻擋該次請求（不得上傳任何內容），reasons 可直接顯示給使用者。
- 測試：`tests/test_sensitive_filter.py` 21/21 pass（本機判定各情境、兩種阻擋路徑各自與合併、逗號字串容錯、空條目忽略、無設定=全放行）；全外掛 **41/41 pass**（含 CH-A1/A2 無回歸）。
- 已同步至安裝目錄 `D:\ViberCoding\PDFQuickSign\plugins\chat-provider\service.py`（同步前確認安裝版為舊版、無獨立修改）；主程式測試通過。
- 限制：本輪提供 service 層 API 與設定鍵契約；主程式端設定介面（開關/關鍵字清單編輯 UI）與發送路徑的實際接入屬後續整合工作。


## CH-B1 跨文件問答：2026-11-30

- `service.py` 新增（純內容組裝層，沿用既有 ask() 傳輸層契約）：
  - `MAX_MULTI_DOCS = 5`：同時載入上限。
  - `build_multi_doc_context(docs, per_doc_limit=SUMMARY_CHAR_LIMIT)`：多份 (filename, text) 組裝為單一上下文區塊——各文件以「【檔案：<檔名>】」標註來源段落；空文字文件保留標註並記 note（讓模型知道該檔無內容）；單檔超 20,000 字截斷並記 note；超過 5 份或檔名為空拋 ValueError。回傳 (combined_text, notes)。
  - `build_multi_doc_messages(question, docs, per_doc_limit=..., memory=None)`：產生 [{'role','content'}]——system 提示強調多文件、引用需標明來源檔名；user 內容含全部文件上下文 + 問題；可選 ConversationMemory（CH-A2）插入歷史輪次。
  - `ask_multi(base, model, question, docs, per_doc_limit=..., request_json=None, error_type=RuntimeError, memory=None)`：跨文件問答入口——與 ask() 完全相同的宿主傳輸契約（request_json POST /chat/completions），回應解析失敗/空內容拋 error_type。
- 測試：`tests/test_multi_doc.py` **21/21 pass**（單檔/多檔標註、順序保留、上限 5 份、空列表/空檔名/空問題拋 ValueError、per-file 截斷 note、空文字文件處理、訊息結構、memory 整合、ask_multi 全文件帶入請求、URL 拼接、錯誤回應）；全外掛 **63/63 pass**（含 CH-A1/A2/A3 無回歸）。
- 已同步至安裝目錄 `D:\ViberCoding\PDFQuickSign\plugins\chat-provider\service.py`（同步前確認安裝版為舊版、無獨立修改）；主程式 `test_new_feature_plugins.py` 2/2 pass。
- 限制：每份文件各取前 20,000 字（與單檔摘要同限），5 份合計最多 100,000 字送模型——實際可用量取決於宿主模型的 context window；plugin.py UI 的多文件選擇介面尚未加入（service API 已就緒，UI 端需先收集 ≤5 份 (filename, text) 再呼叫 ask_multi）。


## CH-B2 答案複製／存為 TXT／插入 PDF 註解：2026-11-30

- `service.py` 新增（三動作的 service 層；UI 端呼叫主程式既有 API）：
  - `prepare_copy_text(answer)`：動作 1（複製）——正規化答案文字（strip）供 UI 放剪貼簿；空答案拋 ValueError。
  - `build_answer_txt(answer, source_name=None)`：動作 2（存為 TXT）內容組裝——可選「來源文件：<檔名>」標頭 + 答案正文 + 結尾換行；空答案拋 ValueError。
  - `save_answer_txt(answer, output_dir, filename=None, source_name=None)`：以 O_EXCL 寫出 .txt（永不覆寫既有檔）；名稱衝突自動遞增 `_2`/`_3`…；回傳寫入的 Path；空輸出目錄/空答案拋 ValueError。
  - `build_annotation_payload(answer, page=1)`：動作 3（插入 PDF 註解）——驗證並回傳 `{'preview': str, 'page': int}`，對應主程式 `document_workspace.chat_apply_note()` 讀取的 `chat_preview` + 1-based 頁碼；空答案或頁碼 < 1 拋 ValueError。
  - `insert_annotation(host, answer, page=1)`：設定 `host.chat_preview` 後呼叫 `host.chat_apply_note(page)`（FreeText annotation + `_new_revision()`，與內建 AI Chat 註解流程完全一致，絕非 in-place rewrite）；回傳新 revision descriptor。
- 測試：`tests/test_answer_actions.py` **21/21 pass**（複製正規化/空值、TXT 內容組裝含來源標頭、O_EXCL 不覆寫 + 遞增命名、預設檔名、實際檔案讀回驗證、註解 payload 結構/頁碼驗證、mock host 驗證 chat_preview 設定與 chat_apply_note 呼叫參數正確）；全外掛 **84/84 pass**（含 CH-A1/A2/A3/B1 無回歸）。
- 已同步至安裝目錄 `D:\ViberCoding\PDFQuickSign\plugins\chat-provider\service.py`（同步前確認安裝版為舊版、無獨立修改）；主程式 `test_new_feature_plugins.py` 2/2 pass。
- 限制：複製動作僅回傳文字（實際放剪貼簿由 UI 端執行）；TXT 匯出不含 PDF 版面資訊；插入註解依賴宿主提供 chat_preview/chat_apply_note（主程式 document_workspace 已具備）。plugin.py UI 的三按鈕尚未加入（service API 已就緒）。
# Runtime 遷移（2026-12-01）

目前為 `host` 過渡版；仍呼叫宿主既有 Chat 工具。正式高相容版須依 `RUNTIME_MIGRATION.md` 改為獨立 Worker，自帶並驗證 AI SDK／模型路由依賴，不得新增主程式私有方法依賴。

