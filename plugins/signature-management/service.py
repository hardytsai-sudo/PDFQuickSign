"""Calculate a stable SHA-256 for a local file without modifying it.

SM-A1: validity report data layer — reuses signature-audit explorer results,
does NOT re-implement verification logic. No "verified" verdict is ever
fabricated; unverified items are explicitly marked as such.
"""
import hashlib
import os
from pathlib import Path


def _load_signature_audit_explorer():
    """Dynamically load the signature-audit explorer module (read-only reuse)."""
    import importlib.util
    import sys

    candidates = []
    env_dir = os.environ.get("PDFQUICKSIGN_PLUGIN_DIR")
    if env_dir:
        candidates.append(Path(env_dir) / "signature-audit" / "explorer.py")
    for base in (Path(__file__).resolve().parent, Path.cwd()):
        for parent in [base] + list(base.parents):
            candidates.append(parent / "plugins" / "signature-audit" / "explorer.py")
            candidates.append(parent / "SignatureAudit" / "explorer.py")
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location(
                "_sm_signature_audit_explorer", str(path))
            mod = importlib.util.module_from_spec(spec)
            sys.modules["_sm_signature_audit_explorer"] = mod
            spec.loader.exec_module(mod)
            return mod
    raise ImportError("signature-audit explorer 無法載入（外掛未安裝？）")


def build_validity_report(info, inspect_fn=None):
    """SM-A1: 將既有盤點結果（signature-audit explorer.inspect_file 回傳的 dict）
    轉為逐簽章有效性報告卡資料。

    不重新實作驗證邏輯；絕不偽造「已驗證」——verified 恆為 False，
    信任鏈/撤銷一律標註未驗證/未檢查。

    參數：
      info: explorer.inspect_file(path) 回傳的 dict（含 status/count/details）。
            inspect_fn 保留供日後直接傳路徑時載入 explorer（目前僅接受 dict）。

    回傳 dict：
      {
        'file_name': str,        # 檔名
        'file_path': str,        # 完整路徑
        'status': str,           # explorer 狀態字串
        'count': int,            # 簽章筆數
        'cards': [               # 逐簽章狀態卡
            {
                'signer': str,      # 簽署者（未取得時為 '—'）
                'signed_at': str,   # 時間或 '—'
                'integrity': str,   # 完整性描述
                'trust_chain': str, # 信任鏈狀態（恆含「未驗證」）
                'revocation': str,  # 撤銷狀態（恆為「未檢查」）
                'verified': False,  # 恆為 False，絕不宣稱已驗證
            }, ...
        ],
        'flagged': bool,          # 加密/損毀/非檔案等需人工處理
        'note': str,              # 補充說明（加密、異常等）
      }
    """
    if inspect_fn is not None and not isinstance(info, dict):
        # 容錯：若傳入路徑且提供 inspect_fn，先檢查。
        info = inspect_fn(Path(info))
    status = str(info.get("status", ""))
    count = int(info.get("count", 0) or 0)
    details = info.get("details") or []

    flagged = status in ("已加密／無權限", "讀取異常", "不是檔案",
                         "超過掃描限制", "需轉成新格式")
    note = ""
    if "加密" in status:
        note = f"文件已加密或無權限，無法檢查簽章：{status}"
    elif "異常" in status or "損毀" in status:
        note = f"讀取異常，無法產生效力報告：{status}"
    elif flagged:
        note = f"狀態：{status}（無法產生效力報告）"

    cards = []
    if count > 0 and details:
        for field in details:
            cards.append({
                "signer": str(field.get("name") or "未取得簽署人"),
                "signed_at": str(field.get("date") or "—"),
                "integrity": "含簽章資料",
                # 絕不偽造已驗證：信任鏈一律標註未驗證。
                "trust_chain": "未驗證",
                "revocation": "未檢查",
                "verified": False,
            })
    elif count > 0:
        # 有筆數但無逐欄位細節：單張彙總卡。
        cards.append({
            "signer": f"共 {count} 筆簽章（未取得簽署人）",
            "signed_at": str(info.get("signed_at") or "—"),
            "integrity": "含簽章資料",
            "trust_chain": "未驗證",
            "revocation": "未檢查",
            "verified": False,
        })
    elif status == "未簽署":
        cards.append({
            "signer": "—",
            "signed_at": "—",
            "integrity": "未簽署",
            "trust_chain": "不適用",
            "revocation": "不適用",
            "verified": False,
        })
    else:
        cards.append({
            "signer": "—",
            "signed_at": "—",
            "integrity": status or "無法判斷",
            "trust_chain": "未驗證（請用 Adobe／簽章查驗）",
            "revocation": "未檢查",
            "verified": False,
        })

    return {
        "file_name": str(info.get("name") or Path(str(info.get("path", ""))).name),
        "file_path": str(info.get("path", "")),
        "status": status,
        "count": count,
        "cards": cards,
        "flagged": flagged,
        "note": note,
    }


def format_card(card):
    """SM-A1: 將單張狀態卡渲染為文字（UI 與測試用）。"""
    return (f"簽署者：{card.get('signer','—')}｜時間：{card.get('signed_at','—')}｜"
            f"完整性：{card.get('integrity','—')}｜信任鏈：{card.get('trust_chain','—')}｜"
            f"撤銷：{card.get('revocation','—')}")


def _load_document_compare_service():
    """Dynamically load the document-compare service module (read-only reuse)."""
    import importlib.util
    import sys

    candidates = []
    env_dir = os.environ.get("PDFQUICKSIGN_PLUGIN_DIR")
    if env_dir:
        candidates.append(Path(env_dir) / "document-compare" / "service.py")
    for base in (Path(__file__).resolve().parent, Path.cwd()):
        for parent in [base] + list(base.parents):
            candidates.append(parent / "plugins" / "document-compare" / "service.py")
            candidates.append(parent / "DocumentCompare" / "service.py")
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location(
                "_sm_document_compare_service", str(path))
            mod = importlib.util.module_from_spec(spec)
            sys.modules["_sm_document_compare_service"] = mod
            spec.loader.exec_module(mod)
            return mod
    raise ImportError("document-compare service 無法載入（外掛未安裝？）")


def compare_returned(original_path, returned_path, cancel, compare_fn=None):
    """SM-A2: compare a returned (signed) document against the original.

    Reuses document-compare ``compare()`` — no comparison logic is re-implemented.
    When differences are detected the result is flagged with
    '簽後疑似改動，需人工確認' (never claims tampering as fact).

    Returns a dict:
      {
        'original': str,       # original path
        'returned': str,       # returned path
        'cancelled': bool,     # True if the run was cancelled
        'report': str|None,    # compare() report text (None when cancelled)
        'stats': dict,         # change statistics from compare()
        'has_changes': bool,   # True when any page differs
        'warning': str|None,   # '簽後疑似改動，需人工確認' when has_changes
      }

    Raises ValueError for invalid paths / encrypted PDFs (propagated from
    compare()). Cancelled runs return with cancelled=True and no exception.
    """
    if compare_fn is None:
        dc = _load_document_compare_service()
        compare_fn = dc.compare
    stats = {}
    try:
        report = compare_fn(original_path, returned_path, cancel, stats=stats)
    except TypeError:
        # Backward compatibility: compare() without stats parameter.
        report = compare_fn(original_path, returned_path, cancel)
    if report is None:
        return None  # cancelled — caller checks for None
    has_changes = int(stats.get("pages_changed", 0) or 0) > 0
    note = "簽後疑似改動，需人工確認" if has_changes else "內容比對無差異。"
    return {
        "original": str(original_path),
        "returned": str(returned_path),
        "report": report,
        "stats": stats,
        "flagged": has_changes,
        "note": note,
        # Convenience top-level mirrors for UI / tests.
        "similarity_pct": stats.get("similarity_pct"),
        "pages_changed": stats.get("pages_changed"),
    }


def format_compare_warning(result):
    """SM-A2: render the comparison verdict line for UI / tests."""
    if result.get("cancelled"):
        return "已取消。"
    stats = result.get("stats") or {}
    if not stats:
        return "比對完成（無統計資料）。"
    line = (f"【回收件比對】相似度 {stats.get('similarity_pct','—')}%｜"
            f"有變更頁數 {stats.get('pages_changed','—')}/{stats.get('total_pages','—')}")
    if result.get("warning"):
        line += "｜⚠ " + result["warning"]
    return line


def file_hash(path, cancel):
    path=Path(path)
    if not path.is_file():raise ValueError('請選擇存在的檔案。')
    sha=hashlib.sha256()
    with path.open('rb') as stream:
        before=os.fstat(stream.fileno())
        while True:
            if cancel.is_set():return None
            data=stream.read(1024*1024)
            if not data:break
            sha.update(data)
        after=os.fstat(stream.fileno())
    current=path.stat()
    identity=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)
    if identity(before)!=identity(after) or identity(after)!=identity(current):
        raise RuntimeError('計算時檔案發生變更，請重新計算。')
    return sha.hexdigest()


# ---------------------------------------------------------------------------
# SM-B1: retention policy / archive marking (local JSON record, never modifies PDF)
# ---------------------------------------------------------------------------

import json as _json
import csv as _csv
from datetime import datetime as _dt

# Retention states (stable codes for UI filtering / CSV export).
RETAIN_ACTIVE = "retain_active"      # 保留中
RETAIN_ARCHIVE_READY = "archive_ready"  # 可歸檔
RETAIN_ARCHIVED = "archived"         # 已歸檔

RETENTION_LABELS = {
    RETAIN_ACTIVE: "保留中",
    RETAIN_ARCHIVE_READY: "可歸檔",
    RETAIN_ARCHIVED: "已歸檔",
}

# Default record file location (relative to plugin dir; overridable for tests).
DEFAULT_RECORD_FILE = "retention_records.json"


def _default_record_path():
    """Return the default retention record JSON path."""
    return Path(__file__).resolve().parent / DEFAULT_RECORD_FILE


def _load_records(record_file=None):
    """Load the retention record dict from disk. Returns {} when missing/invalid.

    Record format: {path_string: {'state': str, 'note': str, 'updated_at': str}}
    Never raises; corrupt files are treated as empty (the UI can re-mark).
    """
    path = Path(record_file) if record_file else _default_record_path()
    if not path.is_file():
        return {}
    try:
        data = _json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError, TypeError):
        pass
    return {}


def _save_records(records, record_file=None):
    """Atomically write the retention record dict to disk (tmp + rename)."""
    path = Path(record_file) if record_file else _default_record_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(_json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def mark_retention(file_path, state, note="", record_file=None):
    """SM-B1: set the retention state for one file (local JSON only).

    Args:
        file_path: the PDF/document path to mark (stored as a string key).
        state: one of RETAIN_ACTIVE / RETAIN_ARCHIVE_READY / RETAIN_ARCHIVED.
        note: optional free-text remark (stripped; max 500 chars).
        record_file: override the JSON record location (tests).

    Returns the updated record dict for this file:
        {'path': str, 'state': str, 'note': str, 'updated_at': str}

    Raises ValueError for an unknown state. Never touches the PDF itself.
    """
    if state not in RETENTION_LABELS:
        raise ValueError(f"未知的保留狀態：{state!r}（可選：{', '.join(RETENTION_LABELS)}）")
    key = str(file_path or "").strip()
    if not key:
        raise ValueError("檔案路徑不可為空。")
    note = str(note or "").strip()[:500]
    records = _load_records(record_file)
    entry = {
        "state": state,
        "note": note,
        "updated_at": _dt.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    records[key] = entry
    _save_records(records, record_file)
    return {"path": key, **entry}


def unmark_retention(file_path, record_file=None):
    """Remove the retention mark for a file. Returns True if an entry was removed."""
    key = str(file_path or "").strip()
    if not key:
        raise ValueError("檔案路徑不可為空。")
    records = _load_records(record_file)
    if key in records:
        del records[key]
        _save_records(records, record_file)
        return True
    return False


def list_retention(state=None, search="", record_file=None):
    """SM-B1: list retention marks, optionally filtered by state and/or keyword.

    Args:
        state: optional retention state code to filter by.
        search: optional case-insensitive substring matched against path + note.
        record_file: override the JSON record location (tests).

    Returns a list of dicts sorted by updated_at descending:
        [{'path': str, 'state': str, 'label': str, 'note': str, 'updated_at': str}, ...]
    """
    records = _load_records(record_file)
    rows = []
    for key, entry in records.items():
        if state and entry.get("state") != state:
            continue
        if search:
            hay = (key + " " + str(entry.get("note", ""))).casefold()
            if str(search).strip().casefold() not in hay:
                continue
        rows.append({
            "path": key,
            "state": entry.get("state", ""),
            "label": RETENTION_LABELS.get(entry.get("state", ""), entry.get("state", "")),
            "note": entry.get("note", ""),
            "updated_at": entry.get("updated_at", ""),
        })
    # Sort by updated_at descending; break ties by path so the order is
    # deterministic when two marks share the same second (Windows clock
    # resolution can be ~15 ms, but strftime has 1-second resolution).
    rows.sort(key=lambda r: (r["updated_at"], r["path"]), reverse=True)
    return rows


def export_retention_csv(rows, output_path):
    """SM-B1: export the retention list to CSV (never overwrites an existing file).

    Uses O_EXCL; raises FileExistsError when the target already exists.
    Returns the written Path.
    """
    import os as _os
    out = Path(output_path)
    if not str(output_path or "").strip():
        raise ValueError("輸出路徑不可為空。")
    if not out.suffix.lower() == ".csv":
        out = out.with_suffix(".csv")
    fh = _os.open(str(out), _os.O_WRONLY | _os.O_CREAT | _os.O_EXCL, 0o644)
    with open(fh, "w", newline="", encoding="utf-8-sig") as f:
        writer = _csv.writer(f)
        writer.writerow(["檔案路徑", "保留狀態", "備註", "更新時間"])
        for r in (rows or []):
            writer.writerow([r.get("path", ""), r.get("label", ""),
                             r.get("note", ""), r.get("updated_at", "")])
    return out


def format_retention_row(row):
    """Render one retention row as a single user-facing line."""
    if not row:
        return ""
    note = f"｜{row['note']}" if row.get("note") else ""
    return f"{row.get('label', '')}｜{row.get('path', '')}{note}｜{row.get('updated_at', '')}"
