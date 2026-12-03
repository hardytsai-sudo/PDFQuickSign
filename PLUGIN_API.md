# PDFQuickSign 本機外掛 API v1

受信任的外掛與主程式在同一程序執行，沒有沙箱。描述檔、安裝方式及開發要求見 `PLUGIN_GUIDE.md`；外掛進入點為 `create_plugin(host, parent)`，可選 `on_focus()`、`can_close()`、`close()`。

入口檔以每個外掛獨立的 Python 套件名稱載入。外掛內自己的套件請使用相對匯入，例如 `from .plugin.core.document import StudioDocument`，不要假定宿主會把外掛目錄加入全域 `sys.path`，也不要使用其他外掛共用的頂層 `plugin` 名稱。這能避免套件名稱衝突，並不構成安全隔離。

載入失敗時宿主清理該外掛已匯入的命名空間，修正後可重新載入。成功載入過的外掛子模組目前可能在同一程序保留快取；升級外掛後應重新啟動主程式，不能假定已熱更新。

新版宿主在載入外掛時，會為該外掛持有跨程序合作式共用鎖，直到程序結束。所有外掛均可由本機外掛選單選擇資料夾或 ZIP 更新，或選擇備份還原；更新前會檢查描述檔與 runtime 完整性並保存整個舊版資料夾，回退也保留被替換版本。若外掛已在目前程序載入，請重新啟動後再操作。備份位於 `plugins/.plugin-backups/<id>/<備份識別碼>/plugin`，設定與 Windows 機密不因更新而刪除，外掛寫入自身程式資料夾的資料保存在舊版備份內，不自動合併進新版。切換失敗會嘗試還原。切換中程序終止時，下一次啟動會依更新紀錄檢查：原位置不存在且備份有效時還原原版；新版已就位時保留新版及備份。位置被其他資料占用、資料損壞或外掛使用中時拒絕覆寫並顯示診斷。此機制已測試程序終止，未保證電腦斷電、磁碟故障或不遵守鎖的程序造成的所有狀況均能復原。更新不執行外掛，不驗證作者身分，只應安裝可信外掛。

鎖位於目前 Windows 使用者的本機資料目錄，只能協調同一使用者且遵守此協定的程序；舊版主程式、其他帳號、手動檔案操作或自行匯入外掛的程式不受保護，更新前必須關閉其他主程式。這不是安全隔離或完整企業部署管理。

更新及回退前，宿主在設定合作鎖內檢查目標版本宣告的欄位是否接受目前已儲存值；一般設定檔中仍有同名值的 `secret` 欄位會被拒絕，避免把明文當成已安全遷移的機密。檢查失敗保留程式與設定，介面內尚未儲存的外掛設定或機密輸入也會阻止更新。未宣告欄位、外掛私有格式、Windows 認證管理員內容與其他程序直接寫檔不受此檢查保護；這不是自動格式遷移或相容性保證。外掛開發者應維持舊設定相容，並自行設計可回退的遷移流程，勿將密碼或文件放入 JSON 設定。

透過主程式介面安裝或更新時，宿主先將套件複製到暫存位置並檢查描述檔，再顯示名稱、ID、版本與缺少的共用頂層模組，更新時另外顯示原版版本。使用者取消時不切換外掛；核准後使用已檢查的暫存副本。模組存在不代表套件、原生元件、版本或功能可用，也不驗證作者身分、來源或數位簽章；只應安裝可信來源。

安裝／更新確認及設定頁會靜態分析外掛入口檔：若入口使用可能與外掛本身子套件衝突的全域匯入，或入口語法無法解析，顯示相容性提示；不會匯入或執行外掛。檢查僅涵蓋入口檔，對條件式匯入可能誤報，也無法找出所有子模組、動態匯入、套件版本或原生相依問題；提示不會阻止安裝，也不能證明安全或相容。外掛自己的套件應使用相對匯入，並在封裝後實測。

宿主支援使用者在設定中啟停所有外掛；停用不會刪除程式與設定，會阻止之後從宿主介面載入。其他已執行的程式不會即時卸載該外掛；這不等同隔離或強制撤銷權限。

使用者可在「設定 → 外掛」勾選已宣告工具列位置的命令，選擇在對應群組直接顯示。每個群組最多顯示兩個外掛命令，使用者固定的命令優先，空位由預設 `common` 命令補足，其他仍在「更多」。停用或缺少模組的外掛不顯示工具列按鈕，但保留選擇；恢復可用後若固定命令超過兩個，依外掛發現順序選取前兩個。設定保存在目前使用者本機，損壞時不覆寫，暫用預設配置。這不會變更外掛描述檔或內建工具按鈕。

執行既有文件工具而不需要資料工作頁的外掛，可回傳 `command_only = True` 的實例並提供 `run()`；使用者從外掛選單點選後執行，完成即關閉該外掛實例，不會新增分頁。OCR、翻譯及 AI Chat 入口採此方式；結果仍由各自原有流程顯示。

## 實驗性描述檔命令

API v1 描述檔可選填 `"commands": [{"id":"compare", "label":"比較文件", "group":"document"}]`。`group` 可為 `document`、`sign`、`translation` 或 `preview`，`preview` 可宣告並檢查 `commands.preview_group` 能力；舊宿主可能不支援該群組。主程式各群組的外掛命令子選單在開啟時讀取宣告，不會執行外掛程式。使用者點選後宿主重新檢查描述檔、載入外掛並呼叫實例的 `run_command(command_id)`。預設 `"mode":"action"`，可用 `run_background` 啟動工作，宿主會保留實例與服務，待全部工作及其回呼完成後呼叫 `close()`；沒有背景工作時立即清理。使用者可由本機外掛選單要求取消全部命令背景工作，關閉主程式時會先詢問。取消是合作式，阻塞的網路或其他作業不一定立即停止，宿主會忽略其後續回呼。

資料工作頁可在命令宣告 `"mode":"workspace"`：宿主建立 `create_plugin(host, parent)`，呼叫 `run_command(command_id)` 後，在主視窗開啟此 `parent` 的工作頁並保留實例，直到工作頁關閉才清理；遵循既有 `on_focus()`、`can_close()`、`close()`。目前每個外掛最多一個工作頁；工作頁已開啟時，宿主切換至該頁並更新觸發情境，若實例提供 `on_workspace_command(command_id)`，宿主會在 Tk 主執行緒呼叫它以處理再次選擇的命令（包括不同命令）。首次開啟仍呼叫 `run_command(command_id)`；未實作新方法的舊外掛維持只切換分頁的行為。外掛可檢查 `host.capabilities` 是否包含 `workspace.command_redispatch`，或在描述檔宣告此必要能力；舊宿主可能忽略必要能力宣告，仍須在執行時自行檢查。回呼發生例外時顯示錯誤並保留工作頁，外掛應自行維持資料一致；背景工作進行中仍受現有命令限制。一次性命令須先關閉工作頁。舊描述檔省略 `mode` 時仍使用 `action`。任意介面位置與多實例工作頁尚未提供。

命令可選填 `"surfaces":["menu","toolbar","context","external"]` 和 `"icon":"editor"`；省略時僅顯示在原有選單。`toolbar` 顯示於指定功能群組，`context` 顯示於 PDF 簽名預覽畫布、PDF 編輯器及主程式 Office 文件面板右鍵選單；不會加入 Word／Excel／PowerPoint 本身的右鍵選單。`external` 只允許主程式啟動參數或其他受控整合以完整 `plugin-id:command-id` 呼叫，不會出現在文件選單、工具列或右鍵選單；使用此位置應同時宣告 `commands.external_surface` 必要能力，避免舊宿主誤判描述檔。依命令宣告的文件類型決定可用狀態。PDF 編輯器中執行命令會先退出編輯模式；若有未套用編輯，使用者確認後先產生未簽署工作稿，再重新檢查並執行命令。取消則保留編輯狀態。外掛可讀取選取範圍描述資料；Office 內容仍以磁碟版為準，無法取得 Office 軟體尚未儲存的修改。圖示接受 `page`、`editor`、`seal`、`pen`、`chat`、`fit`、`save`、`translate`、`pdf`、`folder`、`folder-audit`、`settings`、`zoom-in`、`zoom-out`、`pointer`、`mail`、`prev`、`next`，預設 `page`；擴充的後十一項可宣告並檢查 `commands.extended_icons`，舊宿主可能拒絕描述檔；按鈕文字最多顯示 24 字，提示顯示完整名稱。安裝時或在設定「外掛」按重新整理時更新工具列；直接複製外掛後需重新整理或重啟。主程式控制外觀與排列。

工具列命令可選填 `"prominence":"common"`（預設）或 `"more"`。使用者未設定偏好時，每個群組最多顯示兩個可用的 `common` 外掛按鈕，依外掛資料夾及命令宣告順序決定；使用者可依前述設定選擇要顯示的命令。其餘 `toolbar` 命令自動放入該群組「更多」的外掛命令子選單，即使未另宣告 `menu` 也不會消失；不會依使用頻率自動排序。

PDF 選取專用命令可在命令宣告 `"requires_selection":true`，同時必須含 `"context"` 位置並宣告 `"requires":"pdf"` 或 `"document"`。未在編輯器選取物件時命令停用，執行前宿主再次檢查選取內容及快照版本；其他入口不會沿用先前選取。舊版 API v1 宿主可能忽略此欄位，外掛仍須自行檢查 `document.editor_selection` 能力及 `get_invocation_context()`，遇到 `None` 或過期時停止。此條件不保證選取文字和位置能唯一對應物件。

命令可選填 `"requires_services":[{"name":"company.workflow_v1","provider":"bpm-provider"}]`，最多八項，並可宣告宿主能力 `services.requirements`。宿主只在指定外掛 ID 已登記對應服務時啟用命令；登記或撤銷會更新工具列，選單及設定頁顯示等待狀態，執行時再次檢查。使用者可在命令選單或「設定 → 外掛」主動開啟提供者，未安裝、停用或缺少元件時會顯示狀態；宿主不會自動載入提供者。開啟工作頁並不保證其服務已就緒，仍由提供者決定何時註冊。服務名稱與外掛 ID 僅用於避免誤接不同提供者，不是數位簽章、作者身分驗證或權限隔離。舊版宿主可能忽略此宣告，外掛仍須在執行時檢查 `describe_service()` 並處理服務不可用；服務也可能在呼叫前關閉。

描述檔可選填 `"requires_modules":["module_name"]`，只宣告由宿主正式承諾提供的共用頂層 Python 模組；最多 20 個。一般第三方依賴不得要求使用者另行 pip，也不得假設主程式剛好已封裝，應使用下述 `runtime`。

### 外掛自帶 runtime

`"runtime":{"mode":"host"}` 表示只使用標準函式庫、外掛自身相對匯入及正式宿主 API。純 Python 私有套件可用 `bundled`：

```json
{"requires_capabilities":["runtime.integrity","runtime.bundled"],"runtime":{"mode":"bundled","python_paths":["runtime/python"],"dll_paths":[],"integrity":"runtime.sha256"}}
```

含原生 DLL、模型、不同 Python ABI 或可能與宿主版本衝突的功能，必須優先封裝為獨立 Worker：

```json
{"requires_capabilities":["runtime.integrity","runtime.worker_package"],"runtime":{"mode":"worker","worker":"runtime/worker.exe","integrity":"runtime.sha256"}}
```

完整性清單每行格式為小寫或大寫 SHA-256、兩個空白、相對路徑，例如 `0123...abcd  runtime/worker.exe`。清單必須恰好涵蓋宣告 runtime 下的全部檔案，不可多檔、少檔、重複、絕對路徑或 `..`。安裝、更新及載入前會驗證；不符即拒絕，且不執行外掛。`bundled` 路徑會附加到宿主搜尋路徑，不能覆蓋宿主既有模組，也不構成真正版本隔離；需要原生或衝突套件時使用 Worker。安裝器不執行 `pip`、安裝腳本或任意下載。外掛若需線上取得模型或 runtime，必須由已驗證的外掛程式在使用者明確確認後下載，並自行驗證發佈者、SHA-256、大小、逾時與回復。

描述檔亦可選填 `"requires_capabilities":["document.pdf_original","jobs"]`，宣告必備宿主能力（最多 40 個、不重複）。支援此欄位的宿主在不執行外掛程式的情況下比較 `PluginServices.capabilities`；缺少時拒絕安裝或發現，並在設定頁顯示診斷。此欄位不會讓不存在的 OAuth、Azure 或 BPM 能力自動出現，也不代表文件、網路或使用者權限已經授權。**舊版 API v1 宿主可能忽略此欄位**，外掛仍須在執行前檢查 `host.capabilities` 和所需方法，並顯示清楚錯誤；不可依賴本欄位作為安全邊界。能力名稱及其語意仍以本文件的實際介面與限制為準。

命令可宣告 `"requires":"pdf"`、`"office"`、`"document"` 或 `"none"`（預設）。首次開啟時前三者要求目前選取對應的文件分頁，不使用停留在其他工作頁時記住的上一份文件。條件不符時選單與工具列停用，執行時重新檢查；同一外掛的背景命令執行時也停用。已開啟工作頁的 workspace 命令可切回既有工作頁。此條件僅判斷主程式文件分頁類型，不能證明文件可讀、使用者有存取權限、憑證有效或文件內容未變更；外掛仍須做各自的檢查。

描述檔可選填 `settings`，主程式在設定 → 外掛直接呈現，不需載入外掛：

```json
"settings": [
  {"key":"enabled", "label":"啟用", "type":"boolean", "default":false},
  {"key":"language", "label":"語言", "type":"choice", "options":["繁中","英文"], "default":"繁中"},
  {"key":"limit", "label":"數量", "type":"integer", "min":1, "max":100, "default":10},
  {"key":"title", "label":"標題", "type":"text", "default":""},
  {"key":"api-token", "label":"API 機密", "type":"secret"}
]
```

一般設定支援 `boolean`、`choice`、`integer`、`text`，每個外掛最多宣告 20 項（含機密）；文字最多 256 字元。按「儲存設定」時驗證後與既有 JSON 中未宣告的鍵合併，透過 `host.read_settings()` 取得；顯示預設值不會自動寫入，外掛應在鍵不存在時自行使用預設。尚未儲存的草稿保留到本次程式關閉，關閉時可選擇儲存、放棄或返回；外掛描述格式改變或已宣告欄位在編輯期間被修改時，草稿不會覆寫設定，可選擇放棄草稿並重新載入。一般設定是本機明文 JSON，**不可用來保存密碼、API key、權杖或文件內容**；尚不支援條件式設定。可在描述檔頂層設定 `settings_category`，值為 `plugins`（預設）、`signature`、`date`、`output`、`appearance`、`ai` 或 `outlook`，指定外掛宣告式設定的預設頁。個別設定欄位可另以 `category` 使用相同值覆寫預設，將不同欄位放到不同既有設定頁；外掛清單顯示所有設定位置。各頁的「儲存此外掛所有設定」會一起驗證並儲存該外掛所有一般欄位，機密仍分別處理。需要逐欄分類時，可宣告並檢查能力 `settings.field_categories`；舊版宿主可能忽略欄位分類及能力宣告。這不移動外掛設定檔、不覆寫主程式設定，也不自動載入外掛。需要依賴此版面時可宣告能力 `settings.categories` 並在執行時檢查，舊版宿主可能忽略宣告並顯示於外掛頁。

`secret` 欄位僅支援 Windows，不能設定 `default`、`options` 或數值範圍。設定頁提供遮罩輸入及個別儲存／刪除，儲存後不回顯，內容保存在目前 Windows 使用者的認證管理員，不寫入外掛設定 JSON；尚未儲存的輸入只留在執行期間，關閉前會詢問。若同名機密已出現在一般 JSON，宿主不會自動搬移或刪除該檔，會提示先備份並安全移除明文。關閉／停用外掛不會自動刪除機密。

宿主現提供 `host.api_version == 1`、`host.capabilities`，以及以下介面：

- `list_open_documents()`：在 Tk 主執行緒列出已開啟的 PDF／Office 文件，每筆含 `path`、`name`、`type`、`token` 與目前是否為選取文件分頁的 `selected`；不讀取文件內容。清單中的 token 是暫時狀態識別，並非檔案雜湊、簽章驗證或完整內容版本；檔案消失會從清單省略。
- `select_open_document(path, expected_token)`：由使用者明確選取後，傳入清單中原路徑與 token，檢查文件仍開啟、狀態未變且不處於 PDF 編輯模式，然後切換主程式分頁並回傳目前文件資訊。清單可能過期，失敗時應重新取得；實際讀取仍須呼叫適當的原始檔／快照介面並檢查其版本。不要在背景執行緒或未經使用者操作時切換。開啟外掛工作頁時所有文件的 `selected` 均可能為 false，`current_document()` 仍指向最後使用的文件。

- `current_document()`：最近選擇且仍在主程式開啟的文件，回傳 `path`、`name`、`type` 及 `token`；無文件回傳 `None`。`document_is_current(token)` 檢查文件身分、部分編輯狀態與檔案狀態，並非密碼學內容雜湊或完整文件版本系統。
- `get_invocation_context()`：能力 `document.editor_selection`。使用者從 PDF 編輯器右鍵執行外掛，且選取了物件時，回傳綁定於套用後工作快照的 `document_token`、`revision` 與 `selection`；未選取或其他入口回傳 `None`。`selection` 包含從 0 開始的 `page`、`coordinate_space='display_points'` 及最多 256 筆 `items`，每筆含 `kind`、顯示座標矩形 `rect`，文字物件另含 `text`。這是描述性快照而非穩定物件識別碼或修改介面，文字與座標不保證精確對應重排後物件，須自行核對；總文字限 100000 字。呼叫時會重新序列化 PDF 並檢查版本，文件變更即拒絕，可能阻塞 UI。傳回值是副本，請勿記錄或自動上傳選取內容。工作頁已開啟時從編輯器再次呼叫可訂閱 `invocation_context_changed`，取得新的描述資料；其他入口再次呼叫時會清除舊內容。
- `read_pdf_page(page=None, expected_revision=None, expected_document_token=None)`：在 Tk 主執行緒讀取已開啟 PDF 的指定頁文字，頁碼從 0 開始；省略時使用目前頁。回傳 `document`、`revision`、`page`、`page_count`、`text`；不回傳可修改的文件物件。`revision` 是記憶體 PDF 序列化快照的 SHA-256，可用於下一次呼叫偵測內容變更；它不是原檔雜湊，也不驗證 PDF 簽章。需綁定身分時同時傳入 `expected_document_token`。目前僅支援 PDF，每頁文字最多 100 萬字元、PDF 快照最多 64 MiB；超過時拒絕。編輯模式或有未套用簽名時拒絕讀取，須先套用或關閉；不提供 OCR、文字選取、直接修改或結果寫入。此方法會同步序列化 PDF，大型文件可能造成短暫延遲，並且大小限制在序列化完成後檢查。
- `read_pdf_snapshot(expected_revision=None, expected_document_token=None)`：在 Tk 主執行緒取得目前 PDF 的完整工作快照，回傳 `document`、`revision`、目前 `page`、`page_count` 與不可變 `pdf_bytes`。PDF 包含已載入記憶體的修改，來源檔和序列化結果均限 64 MiB；序列化結果大小是在記憶體建立後檢查，大文件仍可能短暫耗用記憶體與阻塞介面。與 `read_pdf_page` 共用文件切換、編輯模式與待套用簽名保護。外掛可將取得的位元組交給背景工作，但**不可將此快照當作原始檔位元組、原檔雜湊、保留原有數位簽章的副本或簽署證據**；重新序列化可能使原簽章無效。傳送文件至網路服務前須有使用者明確操作及授權，不得自動上傳。
- `read_open_pdf_snapshots(documents)`：能力 `document.pdf_multi_snapshot`；在 Tk 主執行緒接收使用者從 `list_open_documents()` 選出的 1～10 份 PDF 的 `path` 與 `token`，不切換分頁，按輸入順序回傳與 `read_pdf_snapshot` 相同結構的快照清單。檢查重複、已關閉或過期的文件、編輯模式及待套用簽名，全部快照合計限 64 MiB；任何一份不符合就不回傳部分結果。這是同步序列化，可能阻塞介面、耗用超過結果大小的暫時記憶體。前後 token 檢查不能偵測所有內容變更，也不能阻止其他程序修改檔案；各 `revision` 是工作快照雜湊，不是原始檔雜湊或簽章證據。外掛必須由使用者選擇文件，不能自動上傳，並應先檢查能力是否存在。
- `read_original_pdf(expected_document_token=None, expected_sha256=None)`：在 Tk 主執行緒讀取磁碟 PDF 的**原始位元組**，回傳 `document`、`pdf_bytes`、其 `sha256`、`page_count` 及不同用途的 `working_revision`。有待套用簽名、未保存編輯、編輯工作稿、修復過的 PDF 或目前畫面與磁碟文件不一致時拒絕；應先保存並重新開啟。讀取期間檢查檔案身分、大小及時間，並比對載入文件與磁碟 PDF 的序列化內容。可帶入先前的 `expected_sha256` 拒絕原檔變更，進行 BPM 傳送時應保存這次取得的 `pdf_bytes` 與雜湊，而非事後直接重新開啟路徑。限制 64 MiB，可能同步耗費多倍記憶體及時間。結果不驗證 PDF 簽章、簽署者、信任鏈或撤銷，也不能防止其他程序在回傳後修改檔案；未提供先前雜湊時不保證能偵測所有外部同時寫入或刻意偽造時間戳的情況。實際上傳須由使用者明確操作及授權。
- `read_original_office(expected_document_token=None, expected_sha256=None)`：在 Tk 主執行緒讀取目前 Office 分頁的 DOCX／XLSX／PPTX **磁碟原始位元組**，回傳 `document`、`office_bytes`、`sha256`、`disk_only=True`；來源檔案上限 64 MiB。呼叫會檢查目前文件、讀取前後檔案狀態、可選的先前雜湊與 OOXML 必要封裝目錄，這只是結構初檢，**不是完整 Office 文件或數位簽章驗證**。宿主無法讀取或判斷 Word／Excel／PowerPoint 中尚未儲存的修改；外掛送出、簽署或歸檔前應明確提示使用者先在 Office 儲存並確認使用磁碟版本。呼叫後磁碟檔仍可能變動，應保留本次回傳 bytes 及其雜湊，不要事後直接重新開啟路徑。讀取可能同步佔用記憶體與時間；實際傳送須由使用者明確操作及授權。
- `theme()`、`set_status(text)`：取得色票與更新狀態列。
- `open_document(path)`、`save_current_document()`：透過現有主程式開啟與互動儲存流程；不提供繞過簽章或直接覆寫的捷徑。
- `open_pdf_result(path, source_token, source_revision)`：在 Tk 主執行緒檢查以 `read_pdf_page` 或 `read_pdf_snapshot` 取得的來源文件 token 與 PDF 快照版本，再驗證已存在的結果 PDF，成功後由主程式開啟新分頁。結果不得是來源文件、任何已開啟文件或其硬連結；限制 64 MiB，拒絕符號連結、加密、無頁面、需要修復或格式錯誤的 PDF。宿主不產生、不覆寫、不刪除結果檔，外掛應自行建立安全的獨立結果檔；失敗時該檔仍保留。來源快照不可包含待套用簽名或編輯模式。此檢查不是原檔雜湊、簽章驗證或惡意外掛隔離；驗證後外部程序仍可能修改結果檔。一般 `open_document` 並不自動套用這組來源檢查。
- `open_pdf_result_for_sources(path, sources, active_token)`：能力 `document.pdf_multi_result`。多文件外掛從 `read_open_pdf_snapshots()` 的結果為每份來源組成 `{path, token, revision}`，並提供開始工作時目前文件的 `active_token`；在 Tk 主執行緒呼叫。宿主先檢查目前文件，再核對 1～10 份來源的 token 與完整工作快照雜湊；驗證獨立結果 PDF 後重複核對來源及結果檔案狀態，全部通過才開啟新分頁。任何來源關閉或變更均拒絕，原檔與結果檔不會由此介面覆寫或刪除。來源快照合計限 64 MiB；重複序列化可能阻塞介面與使用較多記憶體。這不是原始檔雜湊、簽章驗證或隔離；檢查後其他程序仍可能更改結果，檔案狀態檢查也不能偵測所有刻意偽造時間戳的修改。
- `open_pdf_bytes_result(data, source_token, source_revision)`：能力 `document.pdf_bytes_result`。外掛交付不可變 PDF 位元組（最多 64 MiB），宿主檢查來源工作快照、驗證未加密且不含簽章欄位／簽署證據的結果，寫入本次主程式的暫存工作目錄，再次檢查來源後開新分頁。此分頁標記為**未儲存的未簽署工作稿**，關閉時沿用保存詢問；預設建議檔名為來源名稱加 `_外掛結果.pdf`，不自動覆寫原檔。回傳工作稿路徑與輸入位元組的 SHA-256。含簽章結果須走適合保留原始位元組的其他流程，不可用此介面當作簽章驗證。暫存工作稿會隨本次程式清理，使用者須自行保存；檢查不是同使用者程序的安全隔離，外部修改、程式異常終止或未保存的資料仍有風險。輸入及來源檢查可能同步耗用記憶體並短暫阻塞 UI。
- `ask_ai(messages, cancel_event=None)`：使用主程式設定的 AI PC、模型及既有憑證環境；同步呼叫，應由使用者主動觸發並在 `run_background` 執行。不自動附帶目前文件；文件內容需由使用者操作明確提供。訊息限 40 則、合計 60,000 字，網路請求未必能立即取消。
- `invoke_tool(action)`：支援 `ocr`、`chat`、`translate`、`pages`、`signature_inventory`、`audit_evidence`、`parallel_signoffs`，沿用現有工具與使用者互動。
- `invoke_tool('translate')` 由宿主顯示目標語言選單並操作目前文件；外掛不需自行要求使用者輸入語言。現有翻譯提供者僅負責工作提交，尚非完整獨立翻譯服務契約。
- `read_settings()`、`write_settings(dict)`：外掛專屬 UTF-8 JSON 設定，位置為 `%LOCALAPPDATA%\PDFQuickSign\plugin_settings\<id>.json`；上限 1 MiB，原子替換。不可儲存 API 金鑰或文件全文。
- `set_secret(name, value)`、`get_secret(name)`、`delete_secret(name)`：在目前 Windows 使用者的認證管理員存取外掛專屬名稱；`get_secret` 不存在時回傳 `None`，`delete_secret` 回傳是否刪除。名稱為小寫英數、底線或連字號且須以英文字母開頭；值為非空字串，UTF-16 最多 2048 位元組。外掛不得記錄或回顯機密；不可將使用者憑證私鑰、PFX 或文件放入此介面。此介面不是 OAuth／Entra 登入、Token 自動更新或權限隔離，同一使用者的其他程序及同程序受信任外掛可能可讀取憑證，處理過程中的字串亦不能保證從記憶體清除。只有使用者明確操作或授權時才使用機密呼叫外部服務。
- `update_settings(changes)`：將指定鍵合併至最新的外掛設定並寫入；與透過宿主 `write_settings`／`update_settings` 的其他程序採用合作式檔案鎖，最多等待約三秒。`write_settings` 仍是完整取代，可能有意移除其他鍵；需要保留其他欄位時使用 `update_settings`。直接修改設定檔或不遵守該鎖的程式不受此保護，且這不是分散式鎖。設定草稿另比對開始編輯時的宣告欄位；發現衝突會拒絕儲存。
- `subscribe(event, callback)`：事件為 `document_changed`、`theme_changed`、`invocation_context_changed`，回傳取消訂閱函式；關閉外掛自動清除。文件分頁切換、關閉或預覽更新導致最近使用文件 token 變化時，工作頁與執行中的命令外掛會收到文件資訊；最後使用文件關閉時可能收到 `None`。翻頁、旋轉、簽名位置變更及頁面重組會在介面閒置時合併通知，相同 token 不重複通知。外掛工作頁被選取時，最近使用文件仍保留。這不是逐次文件內容編輯事件，也無法偵測 token 未涵蓋的所有變動，讀取或交回結果時仍須使用快照／原檔的版本檢查。
- `register_command(label, callback, icon_name=None, help_text='')`：在「文件」工具列群組加入命令，回傳移除函式；圖示須使用主程式已支援的名稱。關閉外掛時自動清除。現在外掛載入後才註冊，不是未載入外掛的自動命令宣告系統。
- `register_settings(title, build)`：在集中設定的「外掛」分類建立設定區；`build(parent)` 在 Tk 主執行緒建立內容，回傳移除函式。外掛關閉時設定區移除，但透過 `write_settings` 保存的值會保留。這不是尚未載入外掛的設定頁宣告系統。
- 本機服務能力 `services.local`：已載入的提供者可在 Tk 主執行緒使用 `register_service(name, handler)` 登記服務，消費者可用 `list_services()` 查詢名稱和提供者 ID，並以 `invoke_service(name, operation, payload)` 呼叫。`name` 為小寫英文、數字或底線構成的點分名稱，例如 `company.workflow_v1`；`operation` 為小寫英文開頭的短識別字。`handler(operation, payload)` 及回傳值均使用 JSON 物件，每個請求與回應上限 64 KiB，宿主會複製資料避免共享可變物件。重複名稱及對同一服務的巢狀呼叫會被拒絕；關閉提供者會自動移除服務，回傳的移除函式也可手動移除。服務只有提供者已開啟時存在，未自動啟動或跨程序持續運作。

  同步呼叫在主執行緒執行，僅適合短時間的本機協調；不得在同步 handler 阻塞網路或做長時間工作。沒有提供者身分驗證、權限隔離或錯誤細節傳遞。此介面不會實作 OAuth、Azure、BPM 或文件傳送；不要在 payload、回傳值或日誌放 token、密碼、私鑰或文件全文。需要外部操作時須由使用者明確操作並由具體服務實作其授權與錯誤處理。同程序外掛均受信任，登記名稱和提供者 ID 不等於可信身分。

- 非同步服務能力 `services.async`：提供者在主執行緒呼叫 `register_async_service(name, handler)`，handler 簽名為 `(operation, payload, cancel_event)`，由背景執行緒執行並回傳 JSON 物件；不能呼叫 Tk 或依賴非執行緒安全的主程式介面。消費者在主執行緒呼叫 `invoke_service_async(name, operation, payload, on_success, on_error, document_token=None, on_progress=None, on_cancelled=None)`，取得工作 ID，可使用 `cancel_job`；完成、錯誤、進度與取消回呼在主執行緒執行。輸入／輸出同樣限 64 KiB，單一提供者最多 16 個並行呼叫。處理函式可檢查取消事件並用 `cancel_event.report(value)` 回報進度。提供者仍有工作時，主程式會要求取消並等待函式返回才能關閉該提供者或程式；取消只屬合作式，無法強制中止已發生的網路或檔案操作。提供者必須自行設定網路逾時、保障敏感資料，並由使用者明確操作觸發外部傳送。服務不會自動啟動，沒有跨程序隔離或提供者身分驗證。

- 二進位附件能力 `services.async_bytes`：提供者可用 `register_async_service(name, handler, accept_binary=True)`，此時 handler 簽名為 `(operation, payload, cancel_event, attachments)`。消費者可先用 `describe_service(name)` 檢查提供者及 `accept_binary`，再在 `invoke_service_async(..., attachments={'document': pdf_bytes})` 明確交付不可變 `bytes`。最多五份、單次合計 64 MiB，整個主程式同時保留的附件上限 128 MiB；取消後要等背景函式返回才釋放額度。鍵是小寫識別字，宿主不把內容寫入設定或日誌，也不在介面內自動選取或上傳文件。可由使用者明確選擇後取得 `read_original_pdf()`／`read_original_office()` 的原始位元組及雜湊，傳給指定可信提供者；工作快照則不保證原始位元組。傳入 `document_token` 可在開始與完成時檢查目前文件，但取消不能撤回已發出的資料，也無法保證 token 覆蓋所有變化。附件與提供者同程序，不是安全隔離、作者身分驗證、簽章信任驗證或上傳授權；使用者須明確同意實際外傳，提供者負責目的地、權限、逾時與敏感資料處理。
- `run_background(work, on_success, on_error, document_token=None, on_progress=None, on_cancelled=None)`：以背景執行緒呼叫 `work(cancel_event)`，進度與完成回呼經由 Tk 主執行緒佇列執行。工作程式可呼叫 `cancel_event.report(value)` 回報進度；宿主會合併尚未顯示的更新，只保留每個工作最新的進度，不能依賴每次回報都送達，也不應用進度事件傳遞必要資料或文件內容。`cancel_job(id)` 只發出合作式取消，不代表工作已停止。外掛工作頁有宿主背景工作時，該外掛宣告式命令會顯示停用，直到完成或取消回呼處理完；外掛自行建立的控制項仍須自行管理狀態。外掛應自行檢查 `cancel_event`，阻塞中的網路請求不會被強制終止；工作函式真正返回前，同程序不允許重新啟動或停用該外掛，並忽略後續進度與結果。若提供 `on_cancelled()`，取消或文件失效的工作函式返回後會於主執行緒呼叫一次，外掛可用它恢復按鈕狀態；外掛已關閉時不呼叫。指定文件 token 時，文件切換或關閉會即時要求取消；進度或完成時也會檢查 token 並忽略過期結果，但不檢查 token 未覆蓋的所有內容變更。關閉含背景工作的外掛工作頁或主程式時會詢問使用者。此保護只涵蓋由宿主啟動的工作及目前程序，不可阻止外掛自行啟動的執行緒或其他程序，也不能撤銷已發生的檔案／網路操作。

除 `work(cancel_event)` 以外，以上介面及 UI 元件需在 Tk 主執行緒使用。外掛關閉時宿主會清除其命令、事件訂閱及回呼；外掛本身仍需關閉自己的資源。

OCR Gateway、翻譯提交、AI Chat 請求與簽章狀態盤點已分別放入 `plugins/ocr-provider`、`plugins/translation-provider`、`plugins/chat-provider`、`plugins/signature-audit`；對應開發資料夾位於 `D:\ViberCoding\PDFQuickSign_Plugin`。另提供 `document-compare` 與 `batch-tools` 的文字比較及本機批次 OCR 初版。主程式仍負責現有介面、文件版本、頁面保真驗證及輸出。移除提供者會使對應功能不可用，其他核心功能仍可使用。

尚未完成通用 Worker RPC、細粒度權限隔離、線上 runtime 下載器、跨帳號部署及斷電故障驗收。現階段 Worker 由外掛自行封裝與通訊；宿主只負責安全複製、完整性驗證、更新與回復。上述能力不得假稱已實作。詳細開發與整合驗收指引位於 `D:\ViberCoding\PDFQuickSign_Plugin\PDFQuickSign_外掛開發與整合指引.md`。


### 封裝後整合測試

完整 `Build_CxFreeze.ps1` 建置後會執行封裝 EXE 的 `--plugin-self-test`，在隔離暫存設定與文件中測試外掛載入，以及單來源和多來源 PDF 位元組結果經命令派送交回，並確認原檔不變。若已安裝 Mermaid，可額外執行封裝 EXE 的 `--mermaid-self-test`，以外掛暫存副本測試工作區載入、MMD／座標副檔保存與 SVG 匯出；非零結束碼表示測試失敗。此測試不修改使用者圖檔，也不代表外掛全部功能驗收。


### 移除外掛

「設定 → 外掛」可移除所有外掛，確認後宿主取得合作式維護鎖，將包含 runtime 的完整外掛資料夾移至 `plugins/.plugin-backups/<id>/<隨機識別碼>/plugin`；設定 JSON、Windows 認證管理員機密及既有更新備份均保留。可在安裝外掛時選取該 `plugin` 資料夾重新安裝；此外掛在本程序曾被載入時須先重新啟動，其他遵守鎖定協定的程序使用中亦會拒絕移除。舊版或其他使用者程序不受此鎖保護；這不是刪除個人資料或安全隔離功能。


### 多來源未簽署 PDF 結果

能力 `document.pdf_multi_bytes_result` 提供 `open_pdf_bytes_result_for_sources(data, sources, active_token)`。`sources` 為一至十筆 `read_open_pdf_snapshots()` 結果衍生的 `{path, token, revision}`，`active_token` 是工作開始時的目前文件 token。宿主在產生暫存工作稿前和開啟前重新檢查目前文件及每份來源快照；變動時拒絕，並清除已建立的暫存檔。結果沿用單來源 API 的 64 MiB、有效 PDF、未簽署及簽署證據檢查，以未保存工作稿開啟，不覆寫來源。預設檔名及來源資料夾以第一筆來源為準；實際保存仍由使用者選擇。快照是序列化的工作內容，不是原始位元組或簽章驗證；不得用此介面傳遞已簽署 PDF。僅與同程序協作，不提供跨程序強一致或外掛隔離。舊宿主可能忽略必要能力宣告，外掛仍須檢查 `host.capabilities`。


### 外掛設定頁管理

主程式「設定 → 外掛」可直接安裝或更新 ZIP／資料夾、還原更新備份、啟停及移除一般外掛；操作後清單立即更新。安裝／更新前仍顯示套件資訊並由使用者確認；已載入外掛受合作式生命週期鎖保護，必要時請先重新啟動主程式。外掛程式仍與主程式同權限，只安裝可信來源。


### 外掛背景工作狀態

「設定 → 外掛」顯示各外掛由宿主管理的背景工作數、取消中與服務使用狀態，並可對單一外掛要求取消其工作及由它提供的進行中服務呼叫。取消為合作式，必須等待工作實際結束；已關閉工作頁但工作尚未退出時顯示等待結束。外掛自行建立的執行緒不在清單內，不能由宿主保證取消。


若單一背景工作以 `cancel_event.report({"percent": 42})` 回報 0–100 的數值，設定頁可顯示百分比；使用 `{"index": 2, "total": 5}` 則顯示「處理第 2／5 項」，不表示前幾項一定成功。宿主只擷取有效數字，不顯示回報中的檔名或其他文字；多個並行工作只顯示數量。進度更新可能合併，取消中及結束後不再顯示進度。


「設定 → 外掛」以可展開的外掛卡片顯示清單，點選名稱可查看狀態、控制及設定。可將含 `plugin.json` 的單一外掛資料夾複製至設定頁顯示的位置並按重新整理；描述檔須在資料夾根目錄，ID 不得與其他外掛重複。發現資料夾不代表程式相容：外掛內部套件應使用相對匯入，宿主以獨立命名空間載入，不會將所有外掛資料夾加入全域匯入路徑。


2026-11-29：設定分類選擇會明確切換分頁；每個外掛列提供開啟、啟用／停用及設定按鈕。主程式定期檢查外掛資料夾與描述檔／入口檔變動，穩定後更新清單及工具列；有未保存設定或機密輸入時延後刷新。這只更新清單，不會重新載入執行中的外掛或自動從網路更新程式，其他子檔案變化不一定偵測。若載入過的外掛仍受合作鎖保護，使用者可確認排程移除，關閉所有 PDFQuickSign 程序後於下次啟動嘗試移至備份；描述檔或入口變更時拒絕，子檔案變更不在此比對範圍。


### 工作頁的檔案操作

外掛工作頁實例可選擇實作 `host_file_actions()`，回傳包含 `open`、`save` 的無參數可呼叫項目；僅在該工作頁被選取時，主程式「檔案 → 開啟／儲存」、Ctrl+O／Ctrl+S 與儲存工具列按鈕派送至該外掛。未提供 `open` 時開啟主程式文件選擇器，未提供 `save` 時不會將儲存錯誤派送至上一個 PDF。外掛須自行處理未儲存確認、對話框、失敗與保存；可檢查 `workspace.file_actions` 能力。


2026-11-29：主視窗提供獨立「外掛」選單，可進入管理、安裝 ZIP 或資料夾；設定清單點外掛名稱可展開詳細設定。
