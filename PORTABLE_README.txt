PDFQuickSign 可攜式版本使用說明
================================

1. 請先完整解壓縮 PDFQuickSign 資料夾。
2. 執行 PDFQuickSign.exe。
3. 不可只複製 PDFQuickSign.exe；_internal、components、assets 與
   outlook_addin 都是執行所需內容。plugins 資料夾用於選配外掛。
4. 若 Windows 顯示來源或安全性警告，請由公司管理員核對發佈者及 ZIP 的
   SHA-256；不要關閉防毒軟體。
5. Outlook 整合、公司 CA 憑證及 AI PC 服務仍需要目標環境的相應設定。

本 ZIP 是多檔可攜式版本，不需要另外安裝 Python。請勿直接在 ZIP 內執行。

打包模式：
- full：包含目前已驗證的完整外掛組合。
- signing-only：純簽署主程式，不附帶任何外掛；日後可由「外掛」選單安裝。
- core-only：保留 OCR、翻譯、AI Chat 與簽章盤點四個 Provider 的舊版相容
  打包模式；主程式已不再依賴它們，新發佈請優先使用 signing-only。
