# PDFQuickSign：AD CS 文件簽署憑證最小設定

本程式不會修改 CA 或憑證範本。請由 AD CS 管理員建立或核准一個
「使用者文件簽署」範本，並把範本顯式設定給部署環境的
`PDFQUICKSIGN_ADCS_TEMPLATE`。

必要條件：

- 發給使用者帳號（Current User），而非電腦、Web 伺服器或共用帳號。
- Subject Alternative Name 包含使用者的 AD UPN；PDFQuickSign 以它和目前
  Windows 登入者比對，避免使用其他員工的憑證。
- Key Usage 包含 `Digital Signature` 或 `Non Repudiation`。
- Enhanced Key Usage 包含 `Document Signing` (`1.3.6.1.4.1.311.10.3.12`)；
  不應只給 Client Authentication。
- 使用者或核准的 AD 群組有該範本的 **Enroll** 權限。
- 私鑰由 Windows CurrentUser 金鑰提供者產生，範本應設定為**不可匯出**。
- 第一階段允許離線簽署：公司根／中繼 CA 必須預先安裝在 Windows 信任存放區。
- 離線簽署僅進行本機憑證鏈、有效日期、用途與密碼學簽署檢查；**不檢查 CRL／OCSP 撤銷狀態**。
- 若要確認簽署時點憑證是否撤銷，必須在有網路時再進行 CRL／OCSP 驗證；離線模式不能宣稱已確認未撤銷。
- 如需要 Acrobat 顯示為受信任，還須在 Acrobat／Adobe 信任設定中匯入或信任
  公司根 CA；這與 CMS 密碼學完整性是兩件不同的事。

部署時可用使用者或系統環境變數設定範本名稱，例如：

```text
PDFQUICKSIGN_ADCS_TEMPLATE=UOC PDF Document Signing
```

「申請個人憑證」會以登入中的使用者呼叫 Windows 原生
`certreq -user -q -enroll <template>`。它不會要求 AD 管理員密碼、不會建立
未知範本請求，也不會匯出 PFX。若電腦未加入網域、VPN／CA 不可達或範本需要
額外核准，程式會回報 Windows 的失敗訊息並保留原始 PDF。

## 2026-11-23：憑證診斷與單機優先

- 按「管理 Windows 個人憑證」會顯示目前使用者憑證庫所有憑證以及不符合簽署條件的原因；原本的 RSA、EKU、UPN、信任鏈要求沒有放寬。
- 「申請個人憑證（AD CS）」先檢查既有可用憑證；沒有憑證、也沒有公司核准範本名稱時，顯示明確的缺口，不自行猜測範本或偽造簽章。
- IT 確認憑證範本**內部名稱**（而非任意顯示名稱）之後，可以在使用者的 Windows PowerShell 執行：

```powershell
[Environment]::SetEnvironmentVariable('PDFQUICKSIGN_ADCS_TEMPLATE', '此處填入IT核准的範本內部名稱', 'User')
```

- 設定後須**完全關閉並重新啟動** PDFQuickSign，再使用「申請個人憑證」。設定環境變數不會自動建立 CA 範本、核發憑證或更改 Enroll 權限。
- 第一次申請可能需要網域、VPN 或可達的公司 AD CS；憑證成功安裝後，PDFQuickSign 的密碼學簽署可在單機離線運作，離線不驗證 CRL／OCSP 新鮮度。
