"""Batch signature inventory: scan a folder, reuse explorer.inspect_file, aggregate.

SA-A3: long-term validity (LTV) detection — structural check only. Reports
whether revocation info (CRL/OCSP) and trusted timestamps are embedded in the
signature, without claiming cryptographic validity or trust.
"""
import csv
from pathlib import Path


# SA-A3: three-state LTV verdicts.
LTV_LONG_TERM = "long_term"    # 可長期驗證（嵌入撤銷資訊 + 可信時間戳）
LTV_EXTERNAL = "external"      # 需外部資源（已解析 CMS，未嵌入 LTV）
LTV_UNKNOWN = "unknown"        # 無法判斷（未簽署／無法解析 CMS）

LTV_LABELS = {
    LTV_LONG_TERM: "可長期驗證",
    LTV_EXTERNAL: "需外部資源（CRL/OCSP/TSA）",
    LTV_UNKNOWN: "無法判斷",
}


def _default_cms_reader(field):
    """Best-effort CMS attribute reader for one signature field dict.

    Returns a dict with keys:
      parsed: bool            — whether the CMS structure was readable at all
      has_crl: bool           — embedded CRL (CertificateRevocationList)
      has_ocsp: bool          — embedded OCSP response
      has_trusted_timestamp: bool — trusted third-party timestamp token

    Never raises. When the field carries no raw CMS bytes or they cannot be
    parsed, returns parsed=False so callers can distinguish 'confirmed absent'
    (external) from 'could not determine' (unknown).
    """
    result = {"parsed": False, "has_crl": False, "has_ocsp": False,
              "has_trusted_timestamp": False}
    raw = field.get("raw") or field.get("cms_bytes")
    if not isinstance(raw, (bytes, bytearray)):
        return result
    try:
        data = bytes(raw)
    except (TypeError, ValueError):
        return result
    # Structural markers inside PKCS#7 / CMS signedData. These byte patterns
    # are informational heuristics for LTV artifact presence; they do NOT
    # validate the signature or the certificate chain.
    try:
        import re
        if re.search(rb"CertificateRevocationList|id-pe-crl", data):
            result["has_crl"] = True
        if re.search(rb"id-pkix-ocsp|OCSPResponse|BasicOCSPResponse", data):
            result["has_ocsp"] = True
        # Trusted timestamp: TSTInfo OID (1.3.6.1.4.1.41469.2) or ESS signing-certs-v2
        if re.search(rb"1\.3\.6\.1\.4\.1\.41469\.2|id-aa-signingCertificateV2", data):
            result["has_trusted_timestamp"] = True
        # Consider it parsed when we found any CMS-ish structure.
        if (result["has_crl"] or result["has_ocsp"]
                or result["has_trusted_timestamp"]
                or b"signedData" in data or b"pkcs7" in data.lower()):
            result["parsed"] = True
    except Exception:
        pass
    return result


def check_ltv(details, cms_reader=None):
    """SA-A3: determine the long-term validity state for a file's signatures.

    Args:
      details: list of signature field dicts (from explorer.inspect_file
               'details'). Empty/None means unsigned or unreadable.
      cms_reader: optional callable(field) -> flags dict (see _default_cms_reader).
                  Injected for tests; defaults to _default_cms_reader.

    Returns a dict:
      {
        'state': 'long_term' | 'external' | 'unknown',
        'label': str,            # human-readable Chinese label
        'checked': int,          # number of signatures examined
        'embedded_revocation': bool,  # any signature embeds CRL or OCSP
        'embedded_timestamp': bool,   # any signature embeds a trusted timestamp
        'note': str,             # limitation note (never claims invalidity)
      }

    Verdict rules:
      - No signatures -> unknown (cannot determine; unsigned/unreadable).
      - At least one signature parsed with BOTH revocation info AND trusted
        timestamp -> long_term.
      - Signatures exist and at least one was parsed, but no full LTV set ->
        external (long-term verification needs external CRL/OCSP/TSA).
      - Signatures exist but none could be parsed -> unknown.

    This is a structural detection only. It never declares a signature
    invalid or a certificate untrusted because LTV artifacts are absent.
    """
    if cms_reader is None:
        cms_reader = _default_cms_reader
    details = list(details or [])
    if not details:
        return {
            "state": LTV_UNKNOWN,
            "label": LTV_LABELS[LTV_UNKNOWN],
            "checked": 0,
            "embedded_revocation": False,
            "embedded_timestamp": False,
            "note": "未偵測到簽章或無法讀取，無法判斷長期有效性。",
        }

    checked = 0
    any_parsed = False
    embedded_revocation = False
    embedded_timestamp = False
    full_ltv = False
    for field in details:
        if not isinstance(field, dict):
            continue
        flags = cms_reader(field) or {}
        parsed = bool(flags.get("parsed"))
        has_crl = bool(flags.get("has_crl"))
        has_ocsp = bool(flags.get("has_ocsp"))
        has_ts = bool(flags.get("has_trusted_timestamp"))
        if not parsed:
            continue
        checked += 1
        any_parsed = True
        revocation = has_crl or has_ocsp
        if revocation:
            embedded_revocation = True
        if has_ts:
            embedded_timestamp = True
        if revocation and has_ts:
            full_ltv = True

    if full_ltv:
        state = LTV_LONG_TERM
        note = ("偵測到嵌入的撤銷資訊與可信時間戳，具備長期驗證條件；"
                "仍建議以信任策略確認憑證來源。")
    elif any_parsed:
        state = LTV_EXTERNAL
        note = ("已解析簽章但未嵌入完整 LTV 資訊；長期驗證需外部 CRL/OCSP/TSA。"
                "此不代表簽章無效，僅標註限制。")
    else:
        state = LTV_UNKNOWN
        note = "有簽章但無法解析 CMS 結構，無法判斷是否嵌入 LTV 資訊。"

    return {
        "state": state,
        "label": LTV_LABELS[state],
        "checked": checked,
        "embedded_revocation": embedded_revocation,
        "embedded_timestamp": embedded_timestamp,
        "note": note,
    }


def _load_explorer():
    """載入 SignatureAudit 的 explorer 模組（同目錄），複用 inspect_file。"""
    import sys
    import importlib.util

    here = Path(__file__).resolve().parent
    candidates = [here / "explorer.py"]
    env_dir = __import__("os").environ.get("PDFQUICKSIGN_PLUGIN_DIR")
    if env_dir:
        candidates.insert(0, Path(env_dir) / "SignatureAudit" / "explorer.py")

    for explorer_path in candidates:
        if explorer_path.is_file():
            name = "signature_audit_service_explorer"
            if name in sys.modules:
                return sys.modules[name]
            spec = importlib.util.spec_from_file_location(name, explorer_path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            return module

    raise RuntimeError("無法找到 SignatureAudit/explorer.py。")


def scan_folder(folder, recursive=False, cancel=None, inspect_fn=None):
    """掃描資料夾，回傳逐檔 inspect_file 結果列表（唯讀，不修改檔案）。

    cancel：具備 is_set() 的合作式取消物件；設定後停止掃描。
    inspect_fn：可注入的檢查函數（預設載入 explorer.inspect_file），供測試 mock。
    上限沿用 explorer.MAX_SCAN。
    """
    folder = Path(folder).expanduser().resolve()
    if not folder.is_dir():
        raise ValueError("請選擇有效的資料夾。")
    if inspect_fn is None:
        explorer = _load_explorer()
        inspect_fn = explorer.inspect_file
        max_scan = getattr(explorer, "MAX_SCAN", 3000)
        allowed = set(getattr(explorer, "ALLOWED_TYPES", {".pdf"}))
    else:
        # 測試注入路徑：使用保守預設，不載入 explorer。
        max_scan = 3000
        allowed = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".md", ".txt"}

    results = []
    directories = [folder]
    seen = 0
    while directories and not (cancel is not None and cancel.is_set()):
        current = directories.pop(0)
        try:
            import os
            with os.scandir(current) as it:
                entries = sorted(it, key=lambda e: e.name.casefold())
        except (OSError, PermissionError):
            continue
        for entry in entries:
            if cancel is not None and cancel.is_set():
                break
            if entry.is_symlink():
                continue
            path = Path(entry.path)
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                if recursive:
                    directories.append(path)
                continue
            if path.suffix.lower() not in allowed:
                continue
            seen += 1
            if seen > max_scan:
                break
            try:
                results.append(inspect_fn(path))
            except (OSError, ValueError, RuntimeError) as exc:
                results.append({"path": str(path), "name": path.name, "status": f"讀取異常：{exc}",
                                "signers": "—", "signed_at": "—", "count": 0,
                                "verification": "無法檢查", "modified": "—", "size": 0})
            if cancel is not None and getattr(cancel, "report", None):
                cancel.report({"index": seen, "total": max_scan, "name": path.name})
        if seen > max_scan:
            break
    return results


def summarize(results):
    """彙總掃描結果：回傳統計 dict。

    keys: total, signed, unsigned, needs_review, errors, total_signatures
    """
    total = len(results)
    signed = sum(1 for r in results if r.get("count", 0) > 0)
    unsigned = sum(1 for r in results if r.get("status") == "未簽署")
    needs_review = sum(1 for r in results
                       if r.get("status") not in ("已簽署（未驗證）", "未簽署"))
    errors = sum(1 for r in results if str(r.get("status", "")).startswith(("讀取異常", "不是檔案")))
    total_signatures = sum(int(r.get("count", 0) or 0) for r in results)
    return {"total": total, "signed": signed, "unsigned": unsigned,
            "needs_review": needs_review, "errors": errors,
            "total_signatures": total_signatures}


def filter_rows(results, mode="全部", search=""):
    """依狀態與關鍵字篩選結果列（對應 UI 的篩選列）。"""
    rows = []
    for r in results:
        if mode == "已簽署" and not (r.get("count", 0) > 0):
            continue
        if mode == "未簽署" and r.get("status") != "未簽署":
            continue
        if mode == "需檢查" and r.get("status") in ("未簽署", "已簽署（未驗證）"):
            continue
        txt = str(search or "").strip().casefold()
        if txt:
            hay = " ".join(str(r.get(f, "")) for f in ("name", "signers", "status")).casefold()
            if txt not in hay:
                continue
        rows.append(r)
    return rows


def format_summary(stats):
    """渲染彙總統計列。"""
    if not stats:
        return ""
    return (f"共 {stats['total']} 份｜已簽 {stats['signed']}｜未簽 {stats['unsigned']}｜"
            f"需檢查 {stats['needs_review']}｜異常 {stats['errors']}｜"
            f"簽章總數 {stats['total_signatures']}")


# SA-A2: 四態狀態碼，供主程式文件列表顯示圖示。
STATUS_UNSIGNED = "unsigned"            # 未簽署
STATUS_SIGNED = "signed"                # 有效（已簽署，未驗證信任鏈）
STATUS_PROBLEM = "problem"              # 有問題（加密/損毀/讀取異常）
STATUS_UNVERIFIABLE = "unverifiable"    # 無法判斷（檔案不存在/非支援格式）

# 狀態碼 → (圖示名稱, 描述) 對照表（供 UI 使用）。
STATUS_CODES = {
    STATUS_UNSIGNED: ("file-text", "未簽署"),
    STATUS_SIGNED: ("badge-check", "有效（未驗證信任鏈）"),
    STATUS_PROBLEM: ("alert-triangle", "有問題"),
    STATUS_UNVERIFIABLE: ("help-circle", "無法判斷"),
}


def status_code(path, inspect_fn=None):
    """傳入 PDF 路徑，回傳四態狀態碼（SA-A2 跨外掛介面）。

    契約：
    - 'unsigned'：檔案存在且無簽章資料。
    - 'signed'：含簽章字典/憑證（不宣稱密碼學有效或憑證可信）。
    - 'problem'：損毀、讀取異常等需人工處理；路徑不存在亦歸此類。
    - 'unverifiable'：加密、無權限等檔案存在但無法驗證狀態。

    僅讀取，不修改檔案；不做信任鏈/撤銷判定。
    inspect_fn：可注入檢查函數（預設載入 explorer.inspect_file），供測試 mock。
    """
    p = Path(path)
    if not p.is_file():
        return STATUS_PROBLEM
    if inspect_fn is None:
        explorer = _load_explorer()
        inspect_fn = explorer.inspect_file
    try:
        info = inspect_fn(p)
    except Exception:
        return STATUS_PROBLEM
    status = str(info.get("status", ""))
    count = int(info.get("count", 0) or 0)
    if count > 0 or "已簽署" in status:
        return STATUS_SIGNED
    if status == "未簽署":
        return STATUS_UNSIGNED
    # 加密、無權限：檔案存在但無法驗證 → unverifiable
    if "加密" in status or "無權限" in status:
        return STATUS_UNVERIFIABLE
    # 損毀、讀取異常等歸為 problem（檔案存在但無法正常盤點）
    if status in ("", "尚未檢查"):
        return STATUS_UNVERIFIABLE
    return STATUS_PROBLEM


def export_csv(results, output_path):
    """將掃描結果寫入 CSV（複用 explorer.write_csv 的防注入規則）。"""
    output_path = Path(output_path)
    columns = [("name", "檔名"), ("path", "完整路徑"), ("status", "簽署狀態"),
               ("signers", "簽署人"), ("signed_at", "簽署時間"), ("count", "簽章數量"),
               ("verification", "驗證狀態"), ("modified", "檔案修改時間"), ("size", "檔案大小（bytes）")]

    def cell(value):
        text = str(value)
        return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text

    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow([label for _, label in columns])
        for item in results:
            writer.writerow([cell(item.get(key, "")) for key, _ in columns])
    return output_path


# ---------------------------------------------------------------------------
# SA-B1: self-signed / untrusted certificate warnings
# ---------------------------------------------------------------------------

# Warning codes (stable, for UI icons / filtering).
WARN_SELF_SIGNED = "self_signed"      # 自簽憑證（subject == issuer）
WARN_UNTRUSTED_CA = "untrusted_ca"    # 發證 CA 不在信任清單
WARN_NO_CERT = "no_cert"             # 有簽章但無憑證資料可供判斷

SA_B1_LABELS = {
    WARN_SELF_SIGNED: "自簽憑證：此憑證未受信任，需人工確認。",
    WARN_UNTRUSTED_CA: "發證 CA 不在信任清單：此憑證未受信任，需人工確認。",
    WARN_NO_CERT: "未取得憑證資料，無法判斷信任狀態（不代表簽章無效）。",
}


def _default_cert_reader(field):
    """Extract certificate subject/issuer names from one signature field dict.

    The explorer's ``details`` entries may carry a ``cert`` or ``certificate``
    key (dict with 'subject'/'issuer', or objects with .subject/.issuer).
    Returns {'has_cert': bool, 'subject': str, 'issuer': str}. Never raises.
    """
    result = {"has_cert": False, "subject": "", "issuer": ""}
    cert = field.get("cert") if isinstance(field, dict) else None
    if cert is None and isinstance(field, dict):
        cert = field.get("certificate")
    if cert is None:
        return result

    def _name(value, attr):
        try:
            if value is None:
                return ""
            if isinstance(value, str):
                return value.strip()
            data = getattr(value, "native", None)
            if isinstance(data, dict):
                for key in ("common_name", "organization_name"):
                    got = str(data.get(key) or "").strip()
                    if got:
                        return got
            raw = getattr(value, attr, None)
            return str(raw or "").strip()
        except (AttributeError, ValueError, TypeError):
            return ""

    subject = _name(getattr(cert, "subject", None) if not isinstance(cert, dict) else cert.get("subject"), "native")
    issuer = _name(getattr(cert, "issuer", None) if not isinstance(cert, dict) else cert.get("issuer"), "native")
    # Also accept plain subject/issuer strings stored directly on the cert dict.
    if not subject and isinstance(cert, dict):
        subject = str(cert.get("subject") or "").strip()
    if not issuer and isinstance(cert, dict):
        issuer = str(cert.get("issuer") or "").strip()
    if subject or issuer:
        result.update({"has_cert": True, "subject": subject, "issuer": issuer})
    return result


def check_certificate_trust(details, cert_reader=None, trusted_cas=None):
    """SA-B1: detect self-signed and untrusted-CA certificates.

    Args:
      details: list of signature field dicts (explorer.inspect_file 'details').
      cert_reader: callable(field) -> {'has_cert', 'subject', 'issuer'};
                   injected for tests, defaults to _default_cert_reader.
      trusted_cas: optional iterable of CA names considered trusted. Names are
                   compared case-insensitively against the issuer name. When
                   None or empty, no CA is treated as trusted (conservative).

    Returns a list of warning dicts (one per problematic signature):
      {'index': int, 'name': str, 'code': str, 'label': str}

    Rules:
      - No cert data on a signed field -> WARN_NO_CERT.
      - subject == issuer (non-empty) -> WARN_SELF_SIGNED.
      - Issuer not in trusted_cas -> WARN_UNTRUSTED_CA (only when the cert is
        not already flagged self-signed; a self-signed cert's issuer is itself).

    This is advisory only: it never declares a signature invalid and never
    modifies any trust store. The UI shows these as warning rows.
    """
    if cert_reader is None:
        cert_reader = _default_cert_reader
    trusted = set()
    for name in (trusted_cas or []):
        t = str(name or "").strip().casefold()
        if t:
            trusted.add(t)

    warnings = []
    details = list(details or [])
    for index, field in enumerate(details):
        info = cert_reader(field) or {}
        name = ""
        if isinstance(field, dict):
            name = str(field.get("name") or "").strip()
        if not info.get("has_cert"):
            warnings.append({"index": index, "name": name,
                             "code": WARN_NO_CERT, "label": SA_B1_LABELS[WARN_NO_CERT]})
            continue
        subject = str(info.get("subject") or "").strip().casefold()
        issuer = str(info.get("issuer") or "").strip().casefold()
        if subject and subject == issuer:
            warnings.append({"index": index, "name": name,
                             "code": WARN_SELF_SIGNED, "label": SA_B1_LABELS[WARN_SELF_SIGNED]})
        elif issuer and issuer not in trusted:
            warnings.append({"index": index, "name": name,
                             "code": WARN_UNTRUSTED_CA, "label": SA_B1_LABELS[WARN_UNTRUSTED_CA]})
    return warnings


def format_trust_warnings(warnings):
    """Render the warning list as user-facing lines (empty string when none)."""
    if not warnings:
        return ""
    return "\n".join(f"⚠ {w.get('label', '')}" for w in warnings)
