# PDFQuickSign 本機外掛

在主程式選擇「文件 → 更多 → 本機外掛 → 安裝外掛資料夾」或「安裝外掛 ZIP」。安裝不會執行外掛；從選單點選後才會載入。外掛與主程式在同一個 Python 程序內執行，具有目前使用者的權限，請只安裝信任的來源。

此專案內的 `Release_cxfreeze\PDFQuickSign\PDFQuickSign.exe` 會安裝及載入 `D:\ViberCoding\PDFQuickSign\plugins`，因此清理打包目錄不會刪除外掛。在沒有原始碼專案的交付環境，外掛放在執行檔旁的 `plugins`。安裝畫面會顯示實際位置；可從同一選單開啟該資料夾。

主程式「設定 → 外掛」可啟用或停用所有外掛；停用會保存狀態、隱藏其宣告的命令入口並禁止新載入，不會刪除程式或設定。若此外掛工作頁、背景工作或未儲存設定草稿存在，請先處理。啟停狀態屬目前 Windows 使用者；另一個已在執行的主程式不會被強制關閉，也不會即時卸載外掛。停用不是程式沙箱或安全隔離。

外掛可用 `runtime` 宣告依賴策略：`host` 僅適合標準函式庫與正式宿主 API；`bundled` 將私有純 Python 套件放在外掛內；含原生 DLL、模型或易衝突版本的功能應使用 `worker`，把完整執行檔及依賴放在外掛包。`bundled`／`worker` 必須提供 `runtime.sha256`，安裝、更新及載入前逐檔驗證。`requires_modules` 只用於少數明確由宿主提供的共用模組，不再作為一般依賴安裝方案。外掛工具列每個群組最多直接顯示兩個命令，其餘移到該群組的「更多」外掛命令；詳細格式見 `PLUGIN_API.md`。

可宣告 `requires_capabilities` 檢查必要宿主能力；由於舊版宿主可能忽略此欄位，外掛執行時仍須檢查 `host.capabilities`。此機制不代表未來的 OAuth、Azure 或 BPM 服務已實作。

外掛資料夾根目錄需有 `plugin.json` 與入口檔案，例如：

```json
{"id":"my-tool","name":"我的工具","version":"1.0.0","api_version":1,"entry":"plugin.py","runtime":{"mode":"host"}}
```

```python
def create_plugin(host, parent):
    # 在 parent 建立 Tk 元件，回傳物件。
    # 可選方法：can_close() -> bool、close()、on_focus()。
    return MyPlugin(host, parent)
```

目前 `host` 另提供文件身分、設定、事件、背景工作、載入後註冊命令與既有工具呼叫；實際介面及限制以 `PLUGIN_API.md` 為準。外掛不可假設主程式封裝了未列入正式 API 的第三方套件；所需元件必須放進自己的 runtime。外掛名稱與 ID 不可重複，更新須走主程式的可回復更新流程。

`D:\ViberCoding\PDFQuickSign_Plugin\Mermaid` 和 `OfficeViewer` 是開發專案，不是目前規格的安裝包：它們缺少根目錄描述檔及 `create_plugin(host, parent)` 入口。OfficeViewer 也依賴目前未封裝的 betteroffice 元件，因此不能宣稱已完成 Office 預覽。現有 `plugins\mermaid` 是已整合的初版，與開發資料夾並非自動同步。

此框架已能攜帶並驗證私有 runtime，但 `bundled` 仍與宿主同一程序，不是版本或權限沙箱；原生套件應封裝成獨立 Worker。Worker 通訊協定及功能仍由各外掛實作並驗收，不能因為執行檔已被複製就宣稱完整隔離或功能完成。
