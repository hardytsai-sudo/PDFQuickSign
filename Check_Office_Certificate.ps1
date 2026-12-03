# Diagnostic only. No enrollment, no private key access or certificate export.
$ErrorActionPreference = 'Stop'
$expectedEku='1.3.6.1.4.1.311.10.3.12'
$now=Get-Date
Write-Host 'PDFQuickSign R21 Office certificate prerequisite check' -ForegroundColor Cyan
foreach($progId in @('Word.Application','Excel.Application','PowerPoint.Application')) {
    try { $found=([type]::GetTypeFromProgID($progId, $false) -ne $null) }
    catch { $found=$false }
    Write-Host ($progId+': '+$(if($found){'registered'}else{'missing'}))
}
$good=@()
foreach($cert in @(Get-ChildItem Cert:\CurrentUser\My)) {
    $document=$false;$digital=$false
    foreach($ext in @($cert.Extensions)) {
        if($ext.Oid.Value -eq '2.5.29.37') {
            $ekus=[System.Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]::new($ext,$ext.Critical)
            foreach($oid in @($ekus.EnhancedKeyUsages)) {if($oid.Value -eq $expectedEku) {$document=$true}}
        }
        if($ext.Oid.Value -eq '2.5.29.15') {
            $ku=[System.Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new($ext,$ext.Critical)
            $digital=(($ku.KeyUsages -band [System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::DigitalSignature) -ne 0)
        }
    }
    $usable=$cert.HasPrivateKey -and $cert.NotBefore -le $now -and $cert.NotAfter -gt $now -and $document -and $digital
    if($document -or $usable) {
        Write-Host ('DocumentSigning: '+$cert.Subject)
        Write-Host ('  Has private key: '+$cert.HasPrivateKey+' | Valid now: '+($cert.NotBefore -le $now -and $cert.NotAfter -gt $now)+' | KU DigitalSignature: '+$digital+' | EKU DocumentSigning: '+$document)
    }
    if($usable){$good+=,$cert}
}
Write-Host ('Eligible Office personal certificates: '+$good.Count) -ForegroundColor $(if($good.Count){'Green'}else{'Yellow'})
if(-not $good.Count){Write-Warning 'Your CA template must issue KU Digital Signature and EKU 1.3.6.1.4.1.311.10.3.12. PDF signing eligibility does not guarantee Office compatibility.'}
