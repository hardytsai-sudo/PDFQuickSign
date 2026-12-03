PDFQuickSign 啟動、封裝與安裝檔說明
========================================

一、從原始碼啟動
--------------------
1. 開啟「命令提示字元」或 PowerShell。
2. 執行：

   cd /d D:\ViberCoding\PDFQuickSign
   Update_and_Start.cmd

二、建置 cx_Freeze 可攜式執行版
---------------------------------
1. 開啟 PowerShell。
2. 執行：

   cd D:\ViberCoding\PDFQuickSign
   powershell -ExecutionPolicy Bypass -File .\Build_CxFreeze.ps1 -Clean

3. 出現下列訊息代表建置及自我測試通過：

   Build and self-test passed

4. 輸出資料夾：

   D:\ViberCoding\PDFQuickSign\Release_cxfreeze\PDFQuickSign\

5. 主程式：

   D:\ViberCoding\PDFQuickSign\Release_cxfreeze\PDFQuickSign\PDFQuickSign.exe

重要：這是 cx_Freeze「多檔可攜式版」。不可只複製 PDFQuickSign.exe，
必須完整複製或壓縮 PDFQuickSign 資料夾，否則 DLL、圖示和 components
內的簽章／Outlook 元件會遺失。

目前建置用 Python 位於：

   .build_venv\Scripts\python.exe

若 .build_venv 不存在，需先安裝 Python，建立虛擬環境，再安裝 requirements.txt
與 cx_Freeze。

三、建置單一安裝程式
------------------------
安裝檔使用 Inno Setup 製作；它會把上述整個可攜式資料夾
收入 PDFQuickSign_Setup.exe。

1. 安裝 Inno Setup 6：

   https://jrsoftware.org/isinfo.php

2. 先執行 cx_Freeze 建置，確認 Release_cxfreeze\PDFQuickSign 存在。
3. 執行：

   cd D:\ViberCoding\PDFQuickSign
   powershell -ExecutionPolicy Bypass -File .\Build_Installer.ps1

如果要指定版本號：

   powershell -ExecutionPolicy Bypass -File .\Build_Installer.ps1 -Version 2026.11.25.R42

4. 安裝檔輸出位置：

   D:\ViberCoding\PDFQuickSign\Release_installer\PDFQuickSign_Setup.exe

安裝程式預設為「單一使用者安裝」，不需管理員權限，會安裝到：

   %LOCALAPPDATA%\Programs\PDFQuickSign

安裝後會建立開始功能表捷徑，並可選擇建立桌面捷徑。

四、發行前檢查
----------------
1. 在沒有安裝 Python 的 Windows 電腦測試安裝、啟動、開啟 PDF 與簽名。
2. 檢查 Release_cxfreeze\PDFQuickSign\components 內的元件是否存在。
3. 保留安裝檔的 SHA-256，供管理員驗證。
4. 若要正式對外發行，應用 Authenticode 程式碼簽章憑證簽署三個 EXE
   與最後的安裝檔。

防毒說明：
本專案使用 cx_Freeze 多檔封裝，不使用 PyInstaller bootloader，可降低
啟發式誤判風險，但不能保證不被防毒軟體阻擋。正式解法是簽署 Authenticode，
並由管理員依簽發者或 SHA-256 建立放行規則，不建議關閉防毒軟體。

五、文件編輯與 Outlook 使用方式（R46）
------------------------------------------
1. PDF 編輯模式中，雙擊既有文字後可直接在原位置輸入；Enter 或點擊其他位置
   套用，Esc 取消。PDF 並非 Office 流式文件，套用時仍會重建該文字區塊，
   不會像 Word 一樣自動重排整份文件。
2. 分頁前方圖示：✓ 已簽署、○ 未簽署、✎ 編輯後未簽署、? 無法判定。
3. Outlook 傳統版的「簽署文件」支援 PDF、DOCX、XLSX、PPTX 附件。
   啟用或更新後必須完全關閉並重新開啟 Outlook，才會載入新版增益集。
4. Office 文件的預覽與內容修改使用 Word、Excel 或 PowerPoint 原生編輯器，
   避免轉檔破壞版面、公式、圖表或物件；PDFQuickSign 負責建立及驗證原生
   Office 數位簽章副本，再加入 Outlook 回覆草稿。
5. Outlook 註冊與啟動路徑固定為：

   D:\ViberCoding\PDFQuickSign\Release_cxfreeze\PDFQuickSign\PDFQuickSign.exe

   不要把主程式改放到 Release_cxfreeze_Rxx 等臨時目錄。

六、主視窗翻譯與 Mermaid 工作分頁（R47）
--------------------------------------------
1. 先開啟一份 PDF 或 Office 文件，再從「編輯 PDF」分類選擇
   「翻譯／Mermaid 工作分頁」。翻譯與 Mermaid 會出現在原本主視窗的分頁列，
   不再另外啟動瀏覽器工作區。
2. 翻譯分頁直接呼叫設定的文件翻譯後端 API，傳送目前原格式文件；後端應回傳
   同格式 PDF／DOCX／PPTX／XLSX，以保留頁面尺寸、圖片、文字框與版面。
   完成後以新的未簽署文件分頁開啟，原始檔不覆寫。
3. Mermaid 分頁直接呼叫 Mermaid Studio API 產生 PNG 預覽。確認後會建立一頁
   未簽署 PDF 分頁；再使用「跨文件頁面整理」拖曳複製或剪下到其他 PDF。
4. OCR 與 AI Chat 仍保留在「OCR／AI 進階工作區」，避免移除原有功能。
5. Windows 個人憑證管理使用系統 MMC 啟動：

   C:\Windows\System32\mmc.exe certmgr.msc

   即使 PDFQuickSign 的憑證清單檢查失敗，仍會嘗試開啟 Windows 憑證管理器，
   並另外顯示檢查錯誤，不再把兩個動作混成同一個失敗訊息。

七、PDF 原位文字編輯（R48）
--------------------------------
1. 在 PDF 編輯模式雙擊既有文字，可直接在原文字位置輸入；不再顯示明顯的
   白色文字框。Enter 或點其他位置套用，Esc 放棄這次輸入。
2. 連續中文字仍以詞組為單位，英數文字以單字為單位，不會退回逐字編輯。
3. 支援旋轉 90／180／270 度頁面的文字座標轉換，也可直接修改文字型
   AcroForm 欄位與 FreeText 註解。
4. 若 PDF 字型的原始字元資料不完整，會以單字擷取結果備援補回可選文字；
   單一異常字形不再造成整頁文字全部消失。
5. 掃描圖片或已轉成向量外框的字沒有真正文字層，無法安全當成原文字修改。
   雙擊時程式會說明原因，完全沒有文字層的頁面可選擇先執行 OCR。
6. R49 起，既有文字不再使用可見的 Entry 控制項；文字、選取範圍與游標直接
   畫在 PDF Canvas 上。並修正 8～10pt 小字因高度門檻而無法開始編輯的問題。
