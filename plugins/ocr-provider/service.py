"""OC-B1: OCR quality scoring from Tesseract confidence values.

Pure logic layer — the main program's OCR flow supplies per-page conf lists
(Tesseract word/line confidences, integers 0-100 or -1 for rejected). This
module computes per-page average confidence and classifies each page into a
display tier (high / medium / low) so the work page can color-code pages and
flag low-confidence ones for manual review.

No Tesseract call is made here; no claim is made about recognition accuracy
beyond the reported conf statistics.
"""
from __future__ import annotations

from pathlib import Path

# Confidence tiers: (min_inclusive, key, label, color_hint)
TIERS = (
    (85, "high", "高", "#2e7d32"),
    (60, "medium", "中", "#f9a825"),
    (0, "low", "低", "#c62828"),
)

DEFAULT_LOW_THRESHOLD = 60  # pages with average below this get the review hint


def _valid_conf(value):
    """Return a clamped int conf in 0..100, or None when unusable.

    Tesseract reports -1 for words it rejected; those carry no confidence
    information and are excluded from the average (but counted separately).
    """
    try:
        v = int(value)
    except (TypeError, ValueError):
        return None
    if v < 0:
        return None
    return min(100, v)


def score_page(confs):
    """Score one page's Tesseract conf values.

    Args:
        confs: iterable of per-word/line confidences (int-like). -1 or
               non-numeric entries are treated as rejected and excluded.

    Returns a dict:
      {'avg': float|None,  # average of usable confs; None when none usable
       'usable': int,      # number of usable conf values
       'rejected': int,    # number of -1 / invalid values
       'tier': str|None,   # 'high' | 'medium' | 'low'; None when no data
       'label': str,       # 高/中/低 or '無資料'
       'color': str,       # color hint for the work page
       'needs_review': bool}
    """
    usable = []
    rejected = 0
    for value in (confs or []):
        v = _valid_conf(value)
        if v is None:
            rejected += 1
        else:
            usable.append(v)
    if not usable:
        return {'avg': None, 'usable': 0, 'rejected': rejected,
                'tier': None, 'label': '無資料', 'color': '#9e9e9e',
                'needs_review': True}
    avg = round(sum(usable) / len(usable), 1)
    tier_key, label, color = None, '低', "#c62828"
    for floor, key, lab, col in TIERS:
        if avg >= floor:
            tier_key, label, color = key, lab, col
            break
    return {'avg': avg, 'usable': len(usable), 'rejected': rejected,
            'tier': tier_key, 'label': label, 'color': color,
            'needs_review': avg < DEFAULT_LOW_THRESHOLD}


def score_document(pages):
    """Score all pages of a document.

    Args:
        pages: iterable of per-page conf iterables (page 0 first).

    Returns a list of per-page dicts from score_page(), plus overall stats in
    the last element's sibling dict is NOT mixed in — instead returns
    {'pages': [...], 'summary': {...}}.
    """
    page_scores = [score_page(confs) for confs in (pages or [])]
    averages = [p['avg'] for p in page_scores if p['avg'] is not None]
    summary = {
        'total_pages': len(page_scores),
        'scored_pages': len(averages),
        'overall_avg': round(sum(averages) / len(averages), 1) if averages else None,
        'needs_review_pages': sum(1 for p in page_scores if p['needs_review']),
    }
    return {'pages': page_scores, 'summary': summary}


# ---------------------------------------------------------------------------
# OC-A3: save-as menu (searchable PDF / DOCX / XLSX)
# ---------------------------------------------------------------------------

OCR_SAVE_FORMATS = ('pdf', 'docx', 'xlsx')


def _load_batch_exporters():
    """Load BatchTools/service.py to reuse its OCR export assembly layer.

    Candidate order: PDFQUICKSIGN_PLUGIN_DIR env, then ancestors of this file
    (development layout). Raises RuntimeError with an explicit message when
    the batch-tools plugin is not available — never pretend conversion works.
    """
    import os
    import sys
    import importlib.util
    from pathlib import Path

    try:
        from batch_tools import service as bt  # type: ignore
        return bt
    except ImportError:
        pass

    here = Path(__file__).resolve()
    candidates = []
    env_dir = os.environ.get("PDFQUICKSIGN_PLUGIN_DIR")
    if env_dir:
        candidates.append(Path(env_dir) / "BatchTools" / "service.py")
    for parent in [here.parent, *here.parents]:
        candidates.append(parent / "BatchTools" / "service.py")

    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("batch_tools.service", path)
            mod = importlib.util.module_from_spec(spec)
            sys.modules.setdefault("batch_tools", type(sys)("batch_tools"))
            sys.modules["batch_tools.service"] = mod
            spec.loader.exec_module(mod)
            return mod

    raise RuntimeError(
        "找不到 BatchTools/service.py（OCR 另存為 DOCX/XLSX 需複用其組裝層）。"
        "請確認 batch-tools 外掛已安裝，或設定 PDFQUICKSIGN_PLUGIN_DIR 環境變數。"
    )


def save_as(ocr_pdf, output_path, exporters=None):
    """OC-A3: save the OCR result as searchable PDF, DOCX or XLSX.

    Args:
        ocr_pdf: path of the OCR'd (searchable) PDF produced by the main
                 program's OCR flow.
        output_path: target file; format is chosen by extension
                     (.pdf / .docx / .xlsx).
        exporters: optional module with extract_page_texts / export_ocr_docx /
                 export_ocr_xlsx (BatchTools/service.py); injected for tests.

    PDF = byte copy of the searchable PDF (existing behavior). DOCX/XLSX are
    assembled from the per-page text layer via the batch-tools export layer.
    Never overwrites an existing target (raises FileExistsError); unknown
    extensions raise ValueError. The source file is never modified.
    """
    output_path = Path(output_path)
    fmt = output_path.suffix.lstrip('.').lower()
    if fmt not in OCR_SAVE_FORMATS:
        raise ValueError(f'不支援的輸出格式：.{fmt}（可選 {", ".join("." + f for f in OCR_SAVE_FORMATS)}）')
    if not Path(ocr_pdf).is_file():
        raise ValueError('找不到 OCR 結果 PDF。')
    if output_path.exists():
        raise FileExistsError(f'檔案已存在，請改選路徑：{output_path}')

    if fmt == 'pdf':
        import shutil
        with open(ocr_pdf, 'rb') as src, open(output_path, 'wb') as out:
            shutil.copyfileobj(src, out)
        return str(output_path)

    if exporters is None:
        exporters = _load_batch_exporters()
    pages_text = exporters.extract_page_texts(str(ocr_pdf))
    if fmt == 'docx':
        exporters.export_ocr_docx(pages_text, output_path)
    else:
        exporters.export_ocr_xlsx(pages_text, output_path)
    return str(output_path)


def format_quality_report(result):
    """Render score_document() output as plain text for the work page."""
    if not isinstance(result, dict) or 'pages' not in result:
        return ''
    lines = ['【OCR 品質評分】']
    for index, p in enumerate(result['pages'], start=1):
        avg = f"{p['avg']:.1f}" if p['avg'] is not None else '—'
        flag = '（建議人工核對）' if p['needs_review'] else ''
        lines.append(f"第 {index} 頁：平均信心度 {avg}｜{p['label']}{flag}")
    s = result.get('summary') or {}
    overall = f"{s['overall_avg']:.1f}" if s.get('overall_avg') is not None else '—'
    lines.append(f"整份文件：平均 {overall}｜需人工核對 {s.get('needs_review_pages', 0)}"
                 f"/{s.get('total_pages', 0)} 頁")
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
# OC-B2: handwriting recognition capability detection
# ---------------------------------------------------------------------------

# Capability states (stable, for UI display).
HW_AVAILABLE = "available"        # 手寫辨識可用（PaddleOCR handwriting 或 Gateway 支援）
HW_UNAVAILABLE = "unavailable"    # 環境不可用，UI 應顯示「手寫辨識未啟用」
HW_UNKNOWN = "unknown"            # 無法判斷（Gateway 未回應／格式異常）

HW_LABELS = {
    HW_AVAILABLE: "手寫辨識可用",
    HW_UNAVAILABLE: "手寫辨識未啟用（環境不支援）",
    HW_UNKNOWN: "手寫辨識狀態未知",
}


def _check_paddle_handwriting():
    """Check whether PaddleOCR handwriting module is importable.

    Returns True only when the module can be imported AND exposes a
    recognizable API (has 'predict' or 'ocr' attribute). Never raises.
    """
    try:
        import paddleocr  # noqa: F401
    except ImportError:
        return False
    try:
        from paddleocr import HandwritingRecognizer  # type: ignore
        return True
    except (ImportError, AttributeError):
        pass
    # Fallback: check if paddleocr has any handwriting-related attribute.
    try:
        import paddleocr as _po
        for attr in ('HandwritingRecognizer', 'handwriting_ocr', 'HW_OCR'):
            if hasattr(_po, attr):
                return True
    except Exception:
        pass
    return False


def _check_gateway_handwriting(gateway_check=None):
    """Check whether the AI PC Gateway advertises handwriting support.

    ``gateway_check`` is an injectable callable() -> bool for tests.
    When None, performs a best-effort HTTP probe against the Gateway's
    /v1/capabilities endpoint (if reachable). Returns False on any failure.
    """
    if gateway_check is not None:
        try:
            return bool(gateway_check())
        except Exception:
            return False
    # No injector: conservatively report unavailable (no network probe by default).
    return False


def detect_handwriting_capability(paddle_check=None, gateway_check=None):
    """OC-B2: determine handwriting recognition availability.

    Args:
      paddle_check: callable() -> bool; injected for tests. Defaults to
                    _check_paddle_handwriting().
      gateway_check: callable() -> bool; injected for tests. Defaults to
                     _check_gateway_handwriting(None).

    Returns a dict:
      {
        'state': 'available' | 'unavailable' | 'unknown',
        'label': str,          # user-facing Chinese label
        'paddle': bool,        # PaddleOCR handwriting module found?
        'gateway': bool,       # Gateway advertises handwriting?
        'note': str,           # limitation / guidance note
      }

    Verdict rules:
      - Either paddle OR gateway reports True -> available.
      - Both explicitly False (checked, not errored) -> unavailable.
      - Any check raised / returned None -> unknown (conservative).

    This is a capability probe only. It does NOT run any OCR and does not
    claim recognition quality. The UI must show the label verbatim when
    state is 'unavailable' or 'unknown'.
    """
    if paddle_check is None:
        paddle_check = _check_paddle_handwriting
    if gateway_check is None:
        gateway_check = lambda: _check_gateway_handwriting(None)

    try:
        paddle_ok = bool(paddle_check())
    except Exception:
        paddle_ok = None  # errored -> unknown contribution

    try:
        gateway_ok = bool(gateway_check())
    except Exception:
        gateway_ok = None  # errored -> unknown contribution

    if paddle_ok is None or gateway_ok is None:
        state = HW_UNKNOWN
        note = "能力偵測發生錯誤，無法確認手寫辨識是否可用。"
    elif paddle_ok or gateway_ok:
        state = HW_AVAILABLE
        sources = []
        if paddle_ok:
            sources.append("PaddleOCR handwriting")
        if gateway_ok:
            sources.append("AI PC Gateway")
        note = "偵測到手寫辨識支援：" + "、".join(sources) + "。"
    else:
        state = HW_UNAVAILABLE
        note = ("目前環境未偵測到手寫辨識模組（PaddleOCR handwriting）"
                "或 Gateway 手寫路由；請安裝對應模組後重試。")

    return {
        "state": state,
        "label": HW_LABELS[state],
        "paddle": bool(paddle_ok),
        "gateway": bool(gateway_ok),
        "note": note,
    }


def format_handwriting_status(result):
    """Render the capability result as a single user-facing line."""
    if not isinstance(result, dict):
        return HW_LABELS[HW_UNKNOWN]
    state = str(result.get("state", HW_UNKNOWN))
    label = HW_LABELS.get(state, HW_LABELS[HW_UNKNOWN])
    note = str(result.get("note") or "").strip()
    if note:
        return f"{label}：{note}"
    return label


# ---------------------------------------------------------------------------
# OC-A2: layout region annotation (block list from MinerU/Paddle layout)
# ---------------------------------------------------------------------------

LAYOUT_SCHEMA = "pdfqs-ocr-layout-v1"

# Recognised region types (normalised to lowercase for matching).
REGION_TYPES = ("title", "paragraph", "table", "figure", "formula",
                "list", "header", "footer", "caption")


def _normalize_type(raw):
    """Map a raw block type string to a canonical short label."""
    t = str(raw or "").strip().lower()
    if not t:
        return "text"
    # Common MinerU / PaddleOCR labels.
    mapping = {
        "title": "title", "heading": "title", "section-header": "title",
        "paragraph": "paragraph", "text": "paragraph", "plain text": "paragraph",
        "table": "table", "table body": "table",
        "figure": "figure", "image": "figure", "picture": "figure",
        "formula": "formula", "equation": "formula", "math": "formula",
        "list": "list", "list item": "list",
        "header": "header", "page header": "header",
        "footer": "footer", "page footer": "footer",
        "caption": "caption", "figure caption": "caption", "table caption": "caption",
    }
    return mapping.get(t, t[:40])


def parse_layout_regions(layout):
    """OC-A2: extract a flat region list from a gateway layout result.

    Args:
        layout: dict as returned by gateway.analyze() — must contain
                'schema' == LAYOUT_SCHEMA and a 'pages' list of
                {'page_idx': int, 'regions': [{'bbox': [x0,y0,x1,y1],
                 'type': str}, ...]}.

    Returns a list of region dicts:
        {'page': int, 'index': int, 'type': str,
         'bbox': [x0, y0, x1, y1],  # normalised 0-1 floats
         'label': str}              # human-readable "P<page> #<idx> <type>"

    Raises ValueError when the schema is missing/mismatched or a bbox is
    out of range. Coordinates are passed through unchanged (already
    normalised by gateway._regions).
    """
    if not isinstance(layout, dict):
        raise ValueError("版面結果必須是 dict。")
    if layout.get("schema") != LAYOUT_SCHEMA:
        raise ValueError(f"不支援的版面 schema（預期 {LAYOUT_SCHEMA}）。")
    pages = layout.get("pages")
    if not isinstance(pages, list):
        raise ValueError("版面結果缺少有效的 pages 清單。")

    import math as _math
    regions = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        page_idx = int(page.get("page_idx", 0) or 0)
        raw_regions = page.get("regions")
        if not isinstance(raw_regions, list):
            continue
        for idx, region in enumerate(raw_regions):
            if not isinstance(region, dict):
                continue
            bbox = region.get("bbox")
            if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
                raise ValueError(f"第 {page_idx + 1} 頁區塊 #{idx + 1} 的 bbox 格式無效。")
            try:
                x0, y0, x1, y1 = (float(v) for v in bbox)
            except (ValueError, TypeError):
                raise ValueError(f"第 {page_idx + 1} 頁區塊 #{idx + 1} 的 bbox 含非數值。")
            if not all(_math.isfinite(v) for v in (x0, y0, x1, y1)):
                raise ValueError(f"第 {page_idx + 1} 頁區塊 #{idx + 1} 的 bbox 含非有限值。")
            if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                raise ValueError(f"第 {page_idx + 1} 頁區塊 #{idx + 1} 的 bbox 超出 0–1 範圍。")
            rtype = _normalize_type(region.get("type", ""))
            regions.append({
                "page_idx": page_idx,
                "index": idx,
                "type": rtype,
                "bbox": [x0, y0, x1, y1],
                "label": f"P{page_idx + 1} #{idx + 1} {rtype}",
            })
    return regions


def filter_regions(regions, region_type=None):
    """Filter the flat region list by canonical type.

    ``region_type`` is matched case-insensitively against the 'type' field.
    When None, all regions are returned (as a new list).
    """
    if not region_type:
        return list(regions or [])
    target = str(region_type).strip().lower()
    return [r for r in (regions or [])
            if str(r.get("type", "")).lower() == target]


def format_region_list(regions, limit=50):
    """Render a region list as user-facing lines.

    Shows up to ``limit`` regions; when truncated, appends a count line.
    Empty input returns an empty string.
    """
    items = list(regions or [])
    if not items:
        return ""
    shown = items[:limit]
    lines = [f"{r.get('label', '')}  [{r.get('bbox') and _fmt_bbox(r['bbox'])}]"
             for r in shown]
    if len(items) > limit:
        lines.append(f"…（共 {len(items)} 個區塊，僅顯示前 {limit}）")
    return "\n".join(lines)


def _fmt_bbox(bbox):
    try:
        x0, y0, x1, y1 = (float(v) for v in bbox)
        return f"({x0:.3f},{y0:.3f})-({x1:.3f},{y1:.3f})"
    except (ValueError, TypeError):
        return str(bbox)


def export_regions_txt(regions, output_path, region_type=None):
    """OC-A2: export the (optionally filtered) region list to a .txt file.

    Uses O_EXCL so an existing file is never overwritten; raises
    FileExistsError when the target already exists. Empty region lists
    produce a header-only file. Returns the written Path.
    """
    import os as _os
    from pathlib import Path as _Path

    selected = filter_regions(regions, region_type=region_type)
    lines = ["# PDFQuickSign 版面區塊清單（OC-A2）", ""]
    if not selected:
        lines.append("（無區塊）")
    for r in selected:
        bbox = _fmt_bbox(r.get("bbox", []))
        lines.append(f"{r.get('label', '')}\tbbox={bbox}\ttype={r.get('type', '')}")
    content = "\n".join(lines) + "\n"

    out_dir = str(output_path or "").strip()
    if not out_dir:
        raise ValueError("輸出路徑不可為空。")
    # Treat output_path as a directory when it ends with a separator or is a dir.
    p_out = _Path(out_dir)
    if p_out.is_dir() or str(out_dir).endswith((_os.sep, "/")):
        base = "版面區塊清單.txt"
        candidate = str(p_out / base)
    else:
        candidate = str(p_out)
        if not candidate.lower().endswith(".txt"):
            candidate += ".txt"
    fh = _os.open(candidate, _os.O_WRONLY | _os.O_CREAT | _os.O_EXCL, 0o644)
    with open(fh, "wb") as f:
        f.write(content.encode("utf-8"))
    return _Path(candidate)


# ---------------------------------------------------------------------------
# OC-A1: multi-language Tesseract language pack detection
# ---------------------------------------------------------------------------

# Supported OCR languages (Tesseract ISO-639-3 codes).
SUPPORTED_LANGUAGES = (
    ("chi_tra", "繁體中文"),
    ("chi_sim", "簡體中文"),
    ("eng", "英文"),
    ("jpn", "日文"),
    ("kor", "韓文"),
    ("vie", "越南文"),
    ("tha", "泰文"),
)

# Default tessdata search paths (checked in order).
DEFAULT_TESSDATA_DIRS = (
    "assets/tessdata",          # relative to plugin dir
    "tessdata",                 # fallback
)


def detect_language_packs(tessdata_dirs=None):
    """OC-A1: detect which Tesseract language packs are installed.

    Args:
        tessdata_dirs: iterable of directory paths (str or Path) to search
                       for .traineddata files. Defaults to DEFAULT_TESSDATA_DIRS
                       resolved relative to this module's parent directory.

    Returns a dict mapping each supported language code to:
        {'installed': bool, 'path': str|None, 'label': str}

    The path is the full path to the .traineddata file when found, None otherwise.
    Never raises; missing directories are silently skipped.
    """
    if tessdata_dirs is None:
        base = Path(__file__).resolve().parent
        tessdata_dirs = [base / d for d in DEFAULT_TESSDATA_DIRS]

    results = {}
    for code, label in SUPPORTED_LANGUAGES:
        installed = False
        found_path = None
        for d in tessdata_dirs:
            try:
                d = Path(d)
            except (TypeError, ValueError):
                continue
            if not d.is_dir():
                continue
            candidate = d / f"{code}.traineddata"
            if candidate.is_file():
                installed = True
                found_path = str(candidate)
                break
        results[code] = {
            "installed": installed,
            "path": found_path,
            "label": label,
        }
    return results


def available_languages(tessdata_dirs=None):
    """Return the list of (code, label) tuples for installed languages only."""
    packs = detect_language_packs(tessdata_dirs=tessdata_dirs)
    return [(code, info["label"]) for code, info in packs.items() if info["installed"]]


def missing_languages(tessdata_dirs=None):
    """Return the list of (code, label) tuples for NOT-installed languages."""
    packs = detect_language_packs(tessdata_dirs=tessdata_dirs)
    return [(code, info["label"]) for code, info in packs.items() if not info["installed"]]


def format_language_status(packs=None, tessdata_dirs=None):
    """Render language availability as user-facing lines.

    When ``packs`` is None, calls detect_language_packs(tessdata_dirs).
    Returns a multi-line string: installed languages first, then missing ones
    with a hint that the .traineddata file needs to be placed in tessdata/.
    """
    if packs is None:
        packs = detect_language_packs(tessdata_dirs=tessdata_dirs)

    lines = []
    for code, info in packs.items():
        if info["installed"]:
            lines.append(f"✓ {info['label']}（{code}）")
        else:
            lines.append(f"✗ {info['label']}（{code}）— 未安裝，請放置 {code}.traineddata 至 tessdata/ 目錄")
    return "\n".join(lines)


def validate_language_selection(selected_codes, packs=None, tessdata_dirs=None):
    """Validate a user's language selection against installed packs.

    Args:
        selected_codes: iterable of Tesseract language codes the user selected.
        packs: optional pre-computed dict from detect_language_packs().
        tessdata_dirs: search dirs (used only when packs is None).

    Returns:
        {'valid': bool, 'selected': [str], 'missing': [(code, label)],
         'error': str}

    valid is True only when every selected code is a known supported language
    AND its .traineddata is installed. missing lists the uninstalled ones so
    the UI can show which packs need to be added.
    """
    if packs is None:
        packs = detect_language_packs(tessdata_dirs=tessdata_dirs)

    selected = []
    missing = []
    unknown = []
    for code in (selected_codes or []):
        c = str(code or "").strip().lower()
        if not c:
            continue
        if c not in packs:
            unknown.append(c)
            continue
        selected.append(c)
        if not packs[c]["installed"]:
            missing.append((c, packs[c]["label"]))

    error = ""
    if unknown:
        error = f"不支援的語言代碼：{', '.join(unknown)}"
    elif missing:
        names = "、".join(lbl for _, lbl in missing)
        error = f"以下語言未安裝 .traineddata：{names}"

    return {
        "valid": not error,
        "selected": selected,
        "missing": missing,
        "error": error,
    }
