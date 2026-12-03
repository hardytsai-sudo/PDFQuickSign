"""Translation job transport; host owns document revisions and validation.

TR-A1: glossary (term list) management — stored as local JSON via
host.read_settings/write_settings. Glossary entries are attached to the
translation submission so the backend can apply preferred translations.
"""
import json


def load_glossary(host):
    """Read the term list from plugin settings via host.read_settings().

    Returns a list of {'source': str, 'target': str} dicts.
    Missing or malformed data yields an empty list (never raises).
    """
    try:
        settings = host.read_settings()
    except Exception:
        return []
    if not isinstance(settings, dict):
        return []
    raw = settings.get("glossary")
    if not isinstance(raw, list):
        return []
    terms = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        src = item.get("source")
        tgt = item.get("target")
        if isinstance(src, str) and isinstance(tgt, str):
            src = src.strip()
            tgt = tgt.strip()
            if src and tgt:
                terms.append({"source": src, "target": tgt})
    return terms


def save_glossary(host, terms):
    """Write the term list to plugin settings via host.write_settings().

    Other keys in existing settings are preserved. Invalid entries are dropped.
    """
    try:
        settings = host.read_settings()
    except Exception:
        settings = {}
    if not isinstance(settings, dict):
        settings = {}
    clean = []
    for item in terms or []:
        if not isinstance(item, dict):
            continue
        src = item.get("source")
        tgt = item.get("target")
        if isinstance(src, str) and isinstance(tgt, str):
            src = src.strip()
            tgt = tgt.strip()
            if src and tgt:
                clean.append({"source": src, "target": tgt})
    settings["glossary"] = clean
    host.write_settings(settings)


def validate_entry(entry):
    """Validate a single glossary entry dict.

    Returns None if valid, or an error message string if invalid.
    """
    if not isinstance(entry, dict):
        return "格式錯誤"
    src = entry.get("source")
    tgt = entry.get("target")
    if not isinstance(src, str) or not src.strip():
        return "原詞不可為空"
    if not isinstance(tgt, str) or not tgt.strip():
        return "譯詞不可為空"
    return None


def add_entry(host, entry):
    """Add a term to the glossary. Raises ValueError on duplicate or invalid."""
    err = validate_entry(entry)
    if err:
        raise ValueError(err)
    src = str(entry["source"]).strip()
    tgt = str(entry["target"]).strip()
    terms = load_glossary(host)
    for t in terms:
        if t["source"] == src:
            raise ValueError(f"術語「{src}」已存在")
    terms.append({"source": src, "target": tgt})
    save_glossary(host, terms)


def remove_entry(host, index):
    """Remove the entry at the given index. Raises ValueError if out of range."""
    terms = load_glossary(host)
    if not isinstance(index, int) or index < 0 or index >= len(terms):
        raise ValueError("索引超出範圍")
    del terms[index]
    save_glossary(host, terms)


def update_entry(host, index, entry):
    """Update the entry at the given index. Raises ValueError if invalid/out of range."""
    err = validate_entry(entry)
    if err:
        raise ValueError(err)
    terms = load_glossary(host)
    if not isinstance(index, int) or index < 0 or index >= len(terms):
        raise ValueError("索引超出範圍")
    src = str(entry["source"]).strip()
    tgt = str(entry["target"]).strip()
    # Check for duplicate source (excluding the entry being updated)
    for i, t in enumerate(terms):
        if i != index and t["source"] == src:
            raise ValueError(f"術語「{src}」已存在")
    terms[index] = {"source": src, "target": tgt}
    save_glossary(host, terms)


def find_entry(host, source):
    """Find the index of an entry by source word. Returns None if not found."""
    terms = load_glossary(host)
    src = str(source or "").strip()
    for i, t in enumerate(terms):
        if t["source"] == src:
            return i
    return None


def build_submit_fields(name, source, target, mode, bilingual, glossary=None):
    """Build the multipart fields dict for a translation submission.

    When ``glossary`` is a non-empty list of {'source','target'} dicts,
    the 'glossary' field is set to a JSON string of that list.
    """
    fields = {
        "paths": name,
        "source": source,
        "target": target,
        "bilingual": str(bool(bilingual)).lower(),
        "layout_mode": mode,
        "order": "original_first",
    }
    if glossary:
        fields["glossary"] = json.dumps(glossary, ensure_ascii=False)
    return fields


# ---------------------------------------------------------------------------
# TR-A2: bilingual side-by-side output
# ---------------------------------------------------------------------------

BILINGUAL_UNSUPPORTED_MESSAGE = "此文件不支援雙語輸出"


def supports_bilingual(backend_info):
    """TR-A2 capability probe.

    ``backend_info`` is the dict returned by the translation backend's
    capability/health endpoint (or None when unknown). The backend advertises
    bilingual support via a 'bilingual' flag or a 'features'/'capabilities'
    list containing 'bilingual'. Unknown/absent info returns False so the UI
    can show the explicit "此文件不支援雙語輸出" message instead of pretending.
    """
    if not isinstance(backend_info, dict):
        return False
    if bool(backend_info.get("bilingual")):
        return True
    for key in ("features", "capabilities"):
        items = backend_info.get(key)
        if isinstance(items, (list, tuple)):
            if "bilingual" in {str(f).casefold() for f in items}:
                return True
    return False


def _as_blocks(blocks):
    """Normalize a block list; a plain string counts as a single block."""
    if blocks is None:
        return []
    if isinstance(blocks, str):
        return [blocks]
    return [str(b) for b in blocks]


def build_bilingual_pairs(source_blocks, translated_blocks):
    """Align source and translated text blocks into comparison pairs.

    Each pair is {'source': str, 'target': str}. Blocks are aligned by index;
    when one side has fewer blocks the missing side is an empty string so the
    layout stays 1:1 (no silent dropping). A plain string input is treated as
    a single block. Whitespace-only blocks are kept as-is so page/paragraph
    rhythm is preserved.
    """
    src = _as_blocks(source_blocks)
    tgt = _as_blocks(translated_blocks)
    width = max(len(src), len(tgt))
    pairs = []
    for i in range(width):
        pairs.append({
            "source": src[i] if i < len(src) else "",
            "target": tgt[i] if i < len(tgt) else "",
        })
    return pairs


def format_bilingual_text(pairs, layout="side_by_side"):
    """Render bilingual pairs as plain text (for preview / TXT export).

    layout: 'side_by_side' -> "原文 | 譯文" per line; 'stacked' -> source line
    followed by target line. Returns a single string.
    """
    lines = []
    for p in pairs or []:
        s, t = str(p.get("source", "")), str(p.get("target", ""))
        if layout == "stacked":
            lines.append(s)
            lines.append(t)
        else:
            lines.append(f"{s} | {t}")
    return "\n".join(lines)


def export_bilingual_html(pairs, output_path, source_name='', target_lang='',
                          layout='side_by_side'):
    """TR-A2: write the bilingual comparison as a standalone HTML file.

    layout 'side_by_side' renders a two-column table (source | translation);
    'stacked' renders each block as a source div followed by a target div.
    Any other layout raises ValueError. Pure string assembly, no external
    dependency. Returns the written Path.
    """
    import html as _html
    from pathlib import Path
    output_path = Path(output_path)
    if layout not in ('side_by_side', 'stacked'):
        raise ValueError(f"不支援的對照版面：{layout}")
    body_parts = []
    for p in pairs or []:
        s = _html.escape(str(p.get("source", "")))
        t = _html.escape(str(p.get("target", "")))
        if layout == 'side_by_side':
            body_parts.append(f"<tr><td class='src'>{s}</td><td class='tgt'>{t}</td></tr>")
        else:
            body_parts.append(f"<div class='block'><div class='src'>{s}</div>"
                              f"<div class='tgt'>{t}</div></div>")
    if layout == 'side_by_side':
        table = ("<table>\n" + "\n".join(body_parts) + "\n</table>")
        extra_style = ("table{border-collapse:collapse;width:100%;}\n"
                       "td{border:1px solid #ccc;padding:.5em .8em;vertical-align:top;"
                       "white-space:pre-wrap;font-size:.95em;}\n"
                       "td.src{background:#fafafa;width:50%;} td.tgt{background:#f4fff6;width:50%;}")
    else:
        table = ("<div class='stacked'>\n" + "\n".join(body_parts) + "\n</div>")
        extra_style = (".block{margin-bottom:1em;border:1px solid #ddd;padding:.5em;}\n"
                       ".src{background:#fafafa;white-space:pre-wrap;font-size:.95em;}\n"
                       ".tgt{background:#f4fff6;white-space:pre-wrap;font-size:.95em;}")
    doc = (
        "<!DOCTYPE html>\n<html lang=\"zh-Hant\">\n<head>\n"
        "<meta charset=\"utf-8\"/>\n"
        f"<title>雙語對照：{_html.escape(str(source_name))} → {_html.escape(str(target_lang))}</title>\n"
        "<style>\n"
        "body{font-family:'Microsoft JhengHei','Noto Sans CJK TC',sans-serif;margin:2em;}\n"
        + extra_style + "\n"
        "</style>\n</head>\n<body>\n"
        f"<h1>雙語對照（原文 / 譯文）</h1>\n"
        f"<p>文件：{_html.escape(str(source_name))}｜目標語言：{_html.escape(str(target_lang))}</p>\n"
        + table + "\n</body>\n</html>\n"
    )
    output_path.write_text(doc, encoding="utf-8")
    return output_path


# ---------------------------------------------------------------------------
# TR-A3: translate scanned documents (OCR before translation)
# ---------------------------------------------------------------------------

OCR_NOTE = "已先執行 OCR 再提交翻譯"


def detect_scanned_pages(page_texts):
    """Return the 1-based page numbers that have no extractable text.

    ``page_texts`` is an iterable of per-page text strings (page 0 first).
    A page counts as scanned when its text is missing or whitespace-only.
    This only reports the absence of a text layer; it makes no claim about
    whether OCR will succeed on those pages.
    """
    scanned = []
    for index, text in enumerate(page_texts or [], start=1):
        if not str(text or "").strip():
            scanned.append(index)
    return scanned


def prepare_translation(pdf_path, target_lang, ocr_fn=None, page_text_fn=None,
                        include_scanned=False):
    """TR-A3: optionally OCR scanned pages before submitting for translation.

    Args:
        pdf_path: path of the PDF to translate.
        target_lang: target language code (passed through unchanged).
        ocr_fn: callable(pdf_path) -> pdf_path; runs the OCR flow (the host's
                Tesseract pipeline) and returns the path of the OCR'd copy.
                Required when scanned pages exist and include_scanned is set.
        page_text_fn: callable(pdf_path) -> list[str] of per-page text;
                injectable for tests. Uses PyMuPDF by default.
        include_scanned: when False, scanned pages are reported but NOT
                OCR'd (the caller can decide); when True they are OCR'd first.

    Returns:
      {'path': str,            # path to submit (OCR'd copy or original)
       'ocr_applied': bool,    # whether OCR was actually run
       'scanned_pages': [...], # 1-based page numbers without text layer
       'total_pages': int}

    Raises ValueError when include_scanned is set but ocr_fn is missing, or
    when the PDF has no pages.
    """
    if page_text_fn is None:
        def page_text_fn(path):
            import pymupdf
            with pymupdf.open(path) as doc:
                return [page.get_text() for page in doc]

    texts = page_text_fn(pdf_path)
    total = len(texts or [])
    if total == 0:
        raise ValueError("文件沒有頁面，無法翻譯。")
    scanned = detect_scanned_pages(texts)

    ocr_applied = False
    path = str(pdf_path)
    if include_scanned and scanned:
        if ocr_fn is None:
            raise ValueError("含掃描頁需先執行 OCR（ocr_fn 未提供）。")
        path = str(ocr_fn(pdf_path))
        ocr_applied = True

    return {'path': path, 'ocr_applied': ocr_applied,
            'scanned_pages': scanned, 'total_pages': total}


def format_ocr_note(result):
    """UI hint for the work page: state whether OCR was applied."""
    if not isinstance(result, dict):
        return ""
    if result.get("ocr_applied"):
        pages = result.get("scanned_pages") or []
        shown = "、".join(str(p) for p in pages[:10])
        more = f" 等 {len(pages)} 頁" if len(pages) > 10 else ""
        return f"{OCR_NOTE}（掃描頁：{shown}{more}）"
    if result.get("scanned_pages"):
        return "偵測到掃描頁但未執行 OCR（未選取「含掃描頁」）"
    return ""


def submit(raw, name, source, target, mode, bilingual, base, multipart, http, error_type, glossary_terms=None):
    fields = build_submit_fields(name, source, target, mode, bilingual, glossary=glossary_terms)
    body, ctype = multipart(fields, name, raw)
    response = http('POST', base + '/jobs', body, {'Content-Type': ctype}, timeout=35, max_bytes=200000)[0]
    try:
        info = json.loads(response)
    except ValueError:
        raise error_type('翻譯服務沒有回傳工作 ID')
    job = info.get('id')
    if not isinstance(job, str) or not job.isalnum() or len(job) > 100:
        raise error_type('翻譯工作 ID 無效')
    return job
