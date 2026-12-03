# 阻塞項目紀錄

## 1. Tk/Tcl 批次測試污染（Python 3.14 + Tk 8.6.15 Windows 環境限制）

**最後更新：** 2026-11-28

**現象：**
- pytest 批次執行多個涉及 `tk.Tk()` 的測試時，前面的測試建立並銷毀 Tk interpreter 後，後續測試再呼叫 `tk.Tk()` 會失敗。
- 錯誤訊息：`_tkinter.TclError: Can't find a usable tk.tcl in the following directories: .../tcl/tcl8.6/tk8.6 ...`（路徑多了一層 `tk8.6`）。
- 有時報錯找不到 `fonts.tcl`、`auto.tcl`、`scrlbar.tcl`、`icons.tcl`、`winTheme.tcl` 等 ttk/tk 檔案。
- 單獨執行任何一個測試都通過；批次執行時間歇性失敗（約 1-2/23-27）。

**根因分析：**
- Python 3.14 + Tk 8.6.15 在 Windows 上，`root.destroy()` 呼叫 C 層級的 `Tcl_DeleteInterp()` 銷毀 interpreter，但 `tcl86t.dll` 與 `tk86t.dll` 仍常駐在同一個 process 記憶體中。
- 第二次 `tk.Tk()` 時，如果環境變數 `TK_LIBRARY` 沒有明確寫入 process 環境中，Tk 的 `Tk_Init()` 會直接拿 Tcl interpreter 的 `info library`（即 `.../tcl/tcl8.6`）當作基準點，並在其後方拼接版本號 `/tk8.6`，導致搜尋路徑變成 `.../tcl/tcl8.6/tk8.6`。
- 部分全域 `auto_path` 或 VFS（虛擬檔案系統）快取在二次初始化時也會因此錯亂。

**已嘗試的修復方案（三次）：**
1. **conftest.py import 時設定環境變數**：在 conftest.py 匯入時建立 `tk.Tk()` 並從 `info library` 推導路徑，設定 `TCL_LIBRARY` 和 `TK_LIBRARY`。部分有效，但 conftest 本身建立 Tk 實例會污染狀態。
2. **純路徑推導不建立 Tk 實例**：改用 `tkinter.__file__` 位置推導 pythoncore 根目錄下的 `tcl/` 資料夾，找到 `tcl8.6` 和 `tk8.6` 並設定環境變數。部分有效，路徑正確但批次執行仍偶爾失敗。
3. **autouse fixture 每個測試前強制重新設定**：加入 `@pytest.fixture(autouse=True)` 在每個測試前強制重新設定 `TCL_LIBRARY` 和 `TK_LIBRARY`。大幅降低發生率（從 1-2/15-16 降到 0-1/23-32），但無法 100% 消除。

**目前狀態：**
- `tests/conftest.py` 已建立，包含路徑推導 + import 時強制設定 + autouse fixture 三重保護。
- 批次測試大部分時候通過（23/23、32/32），但偶爾仍有 1-2 個失敗（間歇性）。
- 所有測試單獨執行都通過。

**結論：**
- 這是 Python 3.14 + Tk 8.6.15 在 Windows 上的已知環境限制，非程式缺陷。
- conftest.py 的修復已大幅降低發生率，但無法完全消除 Tcl 內部狀態污染。
- 不影響實際功能——所有測試單獨執行都通過，批次執行時只有偶爾的 Tcl 狀態污染。

**建議：**
- 等待 Python/Tcl-Tk 上游修復此問題。
- 或在 CI/CD 中將涉及 Tk 的測試拆分到獨立的 pytest process 執行（例如使用 `pytest-forked` 或 `xdist`）。
- 目前以 conftest.py 的三重保護作為最佳可行方案，記錄為環境限制阻塞項目。
