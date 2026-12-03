"""Read-only, page-by-page text comparison."""
import difflib
from pathlib import Path


def compare(left, right, cancel, stats=None):
    """Compare two PDFs page by page; returns the report text (or None if cancelled).

    Backward compatible: without ``stats`` the return value is exactly the plain
    report string as before. When a dict is passed in ``stats``, it is filled with
    change statistics (added_chars, removed_chars, unchanged_chars,
    similarity_pct, pages_changed, total_pages) after a successful run.
    """
    import pymupdf
    paths=[Path(left),Path(right)]
    if any(not p.is_file() or p.suffix.lower()!='.pdf' for p in paths):
        raise ValueError('請選擇兩個現有 PDF 文件。')
    reports=[]; total=0
    added=removed=unchanged=0
    pages_changed=0
    with pymupdf.open(paths[0]) as a, pymupdf.open(paths[1]) as b:
        if a.needs_pass or b.needs_pass:raise ValueError('加密 PDF 請先解鎖。')
        total_pages=max(len(a),len(b))
        if total_pages>200:raise ValueError('比較上限為 200 頁。')
        for index in range(total_pages):
            if cancel.is_set():return None
            before=a[index].get_text(sort=True) if index<len(a) else ''
            after=b[index].get_text(sort=True) if index<len(b) else ''
            total+=len(before)+len(after)
            if total>2_000_000:raise ValueError('文件文字超過比較上限。')
            if not before.strip() and not after.strip():
                reports.append(f'第 {index+1} 頁：沒有可讀文字，掃描頁請先 OCR。');continue
            bl=before.splitlines(); al=after.splitlines()
            sm=difflib.SequenceMatcher(None,bl,al)
            for tag,i1,i2,j1,j2 in sm.get_opcodes():
                bchars=sum(len(x) for x in bl[i1:i2])
                achars=sum(len(x) for x in al[j1:j2])
                if tag=='equal':unchanged+=bchars
                elif tag=='delete':removed+=bchars
                elif tag=='insert':added+=achars
                elif tag=='replace':removed+=bchars;added+=achars
            changes=list(difflib.unified_diff(bl,al,fromfile='原稿',tofile='比較文件',lineterm='',n=2))
            if changes:pages_changed+=1
            reports.append(f'第 {index+1} 頁\n'+ ('\n'.join(changes[:500]) if changes else '文字相同'))
    if stats is not None:
        total_chars=added+removed+unchanged
        similarity=round(unchanged/total_chars*100,1) if total_chars else 100.0
        stats.update({'added_chars':added,'removed_chars':removed,'unchanged_chars':unchanged,
                      'similarity_pct':similarity,'pages_changed':pages_changed,'total_pages':total_pages})
    return '\n\n'.join(reports)


def format_stats(stats):
    """Render the statistics summary line for display above the diff report."""
    if not stats:return ''
    return (f'【變更統計】新增 {stats["added_chars"]} 字元｜刪除 {stats["removed_chars"]} 字元｜'
            f'未變 {stats["unchanged_chars"]} 字元｜相似度 {stats["similarity_pct"]}%｜'
            f'有變更頁數 {stats["pages_changed"]}/{stats["total_pages"]}')


# ---------------------------------------------------------------------------
# DC-A3: report export (HTML / PDF)
# ---------------------------------------------------------------------------

def _safe_name(name):
    """Sanitize a file name for use in an output file name."""
    import re
    base = Path(str(name)).stem or 'document'
    return re.sub(r'[\\/:*?"<>|]', '_', base)[:40]


def build_report_filename(left, right, fmt='html'):
    """Build the export file name: <left>__vs__<right>_<timestamp>.<fmt>."""
    import datetime as dt
    stamp = dt.datetime.now().strftime('%Y%m%d_%H%M%S')
    return f"{_safe_name(left)}__vs__{_safe_name(right)}_{stamp}.{fmt}"


def export_report_html(report, stats, left, right, output_path):
    """DC-A3: write the comparison report as a standalone HTML file.

    Pure string assembly — no external dependency. The file contains the
    statistics summary and the full per-page diff text. Returns the written
    Path. Never modifies the source PDFs.
    """
    import html as _html
    output_path = Path(output_path)
    stats_line = format_stats(stats) if stats else ''
    report_html = _html.escape(report or '').replace('\n', '<br/>')
    doc = (
        "<!DOCTYPE html>\n<html lang=\"zh-Hant\">\n<head>\n"
        "<meta charset=\"utf-8\"/>\n"
        f"<title>文件比較報告：{_html.escape(str(left))} vs {_html.escape(str(right))}</title>\n"
        "<style>\n"
        "body{font-family:'Microsoft JhengHei','Noto Sans CJK TC',sans-serif;margin:2em;}\n"
        "h1{font-size:1.3em;} .stats{background:#f0f4ff;padding:.6em 1em;"
        "border-left:4px solid #4a7;border-radius:4px;}\n"
        "pre{white-space:pre-wrap;font-family:inherit;background:#fafafa;"
        "padding:1em;border:1px solid #ddd;}\n"
        "</style>\n</head>\n<body>\n"
        "<h1>文件比較報告</h1>\n"
        f"<p>原稿：{_html.escape(str(left))}<br/>比較文件：{_html.escape(str(right))}</p>\n"
    )
    if stats_line:
        doc += f'<div class="stats">{_html.escape(stats_line)}</div>\n'
    doc += f"<pre>{report_html}</pre>\n</body>\n</html>\n"
    output_path.write_text(doc, encoding='utf-8')
    return output_path


def export_report_pdf(report, stats, left, right, output_path):
    """DC-A3: write the comparison report as a PDF via ReportLab.

    Uses the built-in CID font 'STSong-Light' for CJK glyphs (no external TTF
    required). Falls back to HTML-only guidance if ReportLab is unavailable.
    Returns the written Path. Never modifies the source PDFs.
    """
    output_path = Path(output_path)
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Preformatted
    except ImportError as exc:
        raise RuntimeError(
            'ReportLab 未安裝，無法匯出 PDF；請改用 HTML 格式。') from exc

    pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
    styles = getSampleStyleSheet()
    cjk = ParagraphStyle('CJK', parent=styles['Normal'], fontName='STSong-Light',
                         fontSize=10, leading=14)
    title_style = ParagraphStyle('TitleCJK', parent=styles['Title'],
                                 fontName='STSong-Light', fontSize=14, leading=18)
    stats_style = ParagraphStyle('StatsCJK', parent=cjk, fontSize=9, leading=12,
                                 backColor='#f0f4ff')

    doc = SimpleDocTemplate(str(output_path), pagesize=A4,
                            leftMargin=2*cm, rightMargin=2*cm,
                            topMargin=2*cm, bottomMargin=2*cm)
    story = []
    story.append(Paragraph('文件比較報告', title_style))
    story.append(Spacer(1, 6))
    story.append(Paragraph(f'原稿：{left}', cjk))
    story.append(Paragraph(f'比較文件：{right}', cjk))
    if stats:
        story.append(Spacer(1, 4))
        story.append(Paragraph(format_stats(stats), stats_style))
    story.append(Spacer(1, 8))
    # Preformatted keeps the diff layout without markup interpretation.
    story.append(Preformatted(report or '', cjk))
    doc.build(story)
    return output_path


def export_report(report, stats, left, right, output_path):
    """DC-A3: unified export entry point.

    Format is inferred from the output file extension (.html / .pdf).
    Returns the written Path.
    """
    output_path = Path(output_path)
    ext = output_path.suffix.lower()
    if ext == '.html':
        return export_report_html(report, stats, left, right, output_path)
    if ext == '.pdf':
        return export_report_pdf(report, stats, left, right, output_path)
    raise ValueError('不支援的匯出格式，請使用 .html 或 .pdf。')


# ---------------------------------------------------------------------------
# DC-A5: signature status comparison (reuses signature-audit explorer)
# ---------------------------------------------------------------------------

def _load_signature_explorer():
    """Load SignatureAudit/explorer.py for reuse (read-only inspect_file)."""
    import sys, os, importlib.util
    here = Path(__file__).resolve().parent
    candidates = []
    env_dir = os.environ.get('PDFQUICKSIGN_PLUGIN_DIR')
    if env_dir:
        candidates.append(Path(env_dir) / 'SignatureAudit' / 'explorer.py')
    candidates.append(here.parent / 'SignatureAudit' / 'explorer.py')
    for explorer_path in candidates:
        if explorer_path.is_file():
            name = 'document_compare_sig_explorer'
            if name in sys.modules:
                return sys.modules[name]
            spec = importlib.util.spec_from_file_location(name, explorer_path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            return module
    raise RuntimeError('無法找到 SignatureAudit/explorer.py，請先安裝 signature-audit 外掛。')


def _signature_summary(info):
    """Reduce an explorer.inspect_file result to the fields shown in DC-A5."""
    if not isinstance(info, dict):
        info = {}
    return {
        'name': str(info.get('name', '')),
        'count': int(info.get('count', 0) or 0),
        'signers': str(info.get('signers', '—')),
        'signed_at': str(info.get('signed_at', '—')),
        'status': str(info.get('status', '—')),
    }


def compare_signatures(left, right, inspect_fn=None):
    """DC-A5: compare signature status of two document versions.

    Both files are inspected read-only via signature-audit's explorer
    (inspect_file). Only presence/count/signers/timestamp differences are
    reported; no cryptographic validity or certificate trust is claimed —
    the 'unverified' distinction from the audit plugin is preserved.

    Args:
        left/right: paths of the two PDF versions.
        inspect_fn: optional callable(path) -> info dict (injected for tests);
                    defaults to SignatureAudit explorer.inspect_file.

    Returns:
        {'left': summary, 'right': summary, 'differences': [str], 'note': str}
    """
    if inspect_fn is None:
        explorer = _load_signature_explorer()
        inspect_fn = explorer.inspect_file
    left_info = inspect_fn(left)
    right_info = inspect_fn(right)
    ls = _signature_summary(left_info)
    rs = _signature_summary(right_info)
    differences = []
    if ls['count'] != rs['count']:
        differences.append(f'簽章數不同：原稿 {ls["count"]} 筆、比較文件 {rs["count"]} 筆')
    if ls['signers'] != rs['signers']:
        differences.append(f'簽署者不同：原稿「{ls["signers"]}」、比較文件「{rs["signers"]}」')
    if ls['signed_at'] != rs['signed_at']:
        differences.append(f'簽署時間不同：原稿 {ls["signed_at"]}、比較文件 {rs["signed_at"]}')
    note = ('僅比對簽章存在性與欄位資訊，未驗證密碼學有效性或憑證信任鏈；'
            '狀態以 signature-audit 盤點結果為準。')
    return {'left': ls, 'right': rs, 'differences': differences, 'note': note}


# ---------------------------------------------------------------------------
# DC-A4: compare after OCR (scanned pages first get a text layer)
# ---------------------------------------------------------------------------

def detect_pages_without_text(pdf_path):
    """Return 1-based page numbers whose extractable text is empty/whitespace.

    Only reports the absence of a text layer; makes no claim about whether
    OCR will succeed on those pages.
    """
    import pymupdf
    with pymupdf.open(str(pdf_path)) as doc:
        return [i + 1 for i, page in enumerate(doc) if not page.get_text().strip()]


def compare_with_ocr(left, right, cancel, stats=None, ocr_fn=None):
    """DC-A4: OCR pages without a text layer first, then run the existing diff.

    Args:
        left/right: paths of the two PDF versions.
        cancel: cooperative cancellation object (same contract as compare()).
        stats: optional dict filled by compare(); additionally receives
               'ocr_applied' (bool) and 'ocr_pages' ({'left': [...], 'right': [...]})
               with 1-based page numbers that lacked a text layer.
        ocr_fn: callable(pdf_path) -> pdf_path; runs the OCR flow (the host's
                Tesseract pipeline, e.g. Workspace.ocr) and returns the path of
                the searchable copy. Required when either version has scanned
                pages; injectable for tests.

    Raises ValueError when scanned pages exist but ocr_fn is missing, or when
    ocr_fn does not produce an existing file. Returns the same report string
    (or None on cancel) as compare().
    """
    left_path = Path(left)
    right_path = Path(right)
    for p in (left_path, right_path):
        if not p.is_file() or p.suffix.lower() != '.pdf':
            raise ValueError('請選擇兩個現有 PDF 文件。')

    left_scanned = detect_pages_without_text(left_path)
    right_scanned = detect_pages_without_text(right_path)
    ocr_applied = False
    new_left, new_right = left_path, right_path

    if left_scanned or right_scanned:
        if ocr_fn is None:
            raise ValueError('偵測到無文字層頁面，需先執行 OCR（ocr_fn 未提供）。')
        if left_scanned:
            candidate = Path(ocr_fn(str(left_path)))
            if not candidate.is_file():
                raise RuntimeError('OCR 未產出檔案，無法繼續比較。')
            new_left, ocr_applied = candidate, True
        if right_scanned:
            candidate = Path(ocr_fn(str(right_path)))
            if not candidate.is_file():
                raise RuntimeError('OCR 未產出檔案，無法繼續比較。')
            new_right, ocr_applied = candidate, True

    report = compare(new_left, new_right, cancel, stats)
    if stats is not None:
        stats['ocr_applied'] = ocr_applied
        stats['ocr_pages'] = {'left': left_scanned, 'right': right_scanned}
    return report


# ---------------------------------------------------------------------------
# DC-A1: visual diff (pixel-level page comparison)
# ---------------------------------------------------------------------------

DEFAULT_DIFF_THRESHOLD = 30   # per-channel absolute difference considered a change
DEFAULT_MIN_AREA = 4          # ignore specks smaller than this (pixels)


def diff_arrays(a, b, threshold=DEFAULT_DIFF_THRESHOLD):
    """Pixel-level difference mask between two rendered page images.

    Args:
        a/b: numpy arrays of identical shape — grayscale (H, W) or RGB
             (H, W, 3), any integer dtype.
        threshold: absolute per-channel difference above which a pixel is
                   considered changed.

    Returns a boolean mask of the same spatial shape (H, W). Raises
    ValueError on shape mismatch (pages rendered at different sizes).
    """
    import numpy as np
    a = np.asarray(a)
    b = np.asarray(b)
    if a.shape != b.shape:
        raise ValueError('兩頁渲染尺寸不一致，無法做像素比較。')
    diff = np.abs(a.astype(np.int16) - b.astype(np.int16))
    if diff.ndim == 3:
        return diff.max(axis=2) > threshold
    return diff > threshold


def find_change_regions(mask, min_area=DEFAULT_MIN_AREA):
    """Extract bounding boxes of changed regions from a boolean mask.

    Uses 4-connectivity connected-component labeling. Returns a list of
    {'x0', 'y0', 'x1', 'y1', 'area'} dicts in scan order (top-left to
    bottom-right); x1/y1 are exclusive. Regions smaller than ``min_area``
    pixels are ignored (rendering noise).
    """
    import numpy as np
    mask = np.asarray(mask, dtype=bool)
    if mask.ndim != 2:
        raise ValueError('mask 必須為二維布林陣列。')
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    regions = []
    label = 0
    for y in range(h):
        mrow = mask[y]
        lrow = labels[y]
        for x in range(w):
            if not (mrow[x] and not lrow[x]):
                continue
            label += 1
            stack = [(x, y)]
            lrow[x] = label
            minx = maxx = x
            miny = maxy = y
            area = 0
            while stack:
                cx, cy = stack.pop()
                area += 1
                if cx < minx: minx = cx
                if cx > maxx: maxx = cx
                if cy < miny: miny = cy
                if cy > maxy: maxy = cy
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < w and 0 <= ny < h and mask[ny, nx] and not labels[ny, nx]:
                        labels[ny, nx] = label
                        stack.append((nx, ny))
            if area >= min_area:
                regions.append({'x0': minx, 'y0': miny, 'x1': maxx + 1,
                                'y1': maxy + 1, 'area': area})
    return regions


def highlight_diff(image, mask, color=(255, 0, 0)):
    """Return a copy of ``image`` with changed pixels painted red.

    ``image`` is a numpy RGB array (H, W, 3); ``mask`` the boolean diff mask.
    The input array is not modified.
    """
    import numpy as np
    image = np.asarray(image)
    mask = np.asarray(mask, dtype=bool)
    if image.ndim != 3 or image.shape[2] != 3:
        raise ValueError('image 必須為 RGB (H, W, 3) 陣列。')
    if image.shape[:2] != mask.shape:
        raise ValueError('mask 尺寸與 image 不一致。')
    out = image.copy()
    out[mask] = color
    return out


def render_page_image(pdf_path, page_index=0, zoom=2.0):
    """Render one PDF page to an RGB numpy array via PyMuPDF."""
    import pymupdf
    from PIL import Image
    with pymupdf.open(pdf_path) as doc:
        if not 0 <= page_index < len(doc):
            raise ValueError('頁索引超出範圍。')
        pix = doc[page_index].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    import numpy as np
    return np.asarray(img)


def visual_diff(left, right, page_index=0, zoom=2.0, threshold=DEFAULT_DIFF_THRESHOLD,
                min_area=DEFAULT_MIN_AREA, renderer=None):
    """DC-A1: pixel-level visual diff of one page between two versions.

    Args:
        left/right: paths of the two PDF versions.
        page_index: 0-based page to compare.
        zoom: render scale (pixels per PDF point).
        threshold/min_area: change detection parameters.
        renderer: optional callable(page_index) -> (a, b) numpy arrays;
                  injected for tests so no real PDF is required.

    Returns:
      {'page': 1-based page number, 'width': W, 'height': H (pixels),
       'zoom': zoom, 'regions': [...], 'region_count': int}
    Region coordinates are in rendered-pixel space; divide by ``zoom`` to
    convert to PDF points. This is a visual comparison only — it does not
    claim anything about text meaning or signature validity.
    """
    if renderer is None:
        a = render_page_image(left, page_index, zoom)
        b = render_page_image(right, page_index, zoom)
    else:
        a, b = renderer(page_index)
    mask = diff_arrays(a, b, threshold)
    regions = find_change_regions(mask, min_area)
    return {'page': page_index + 1, 'width': int(mask.shape[1]),
            'height': int(mask.shape[0]), 'zoom': zoom,
            'regions': regions, 'region_count': len(regions)}


def format_signature_compare(result):
    """Render the DC-A5 comparison as report text for display / export."""
    if not isinstance(result, dict):
        return ''
    lines = ['【簽章狀態比較】']
    for label, key in (('原稿', 'left'), ('比較文件', 'right')):
        s = result.get(key) or {}
        lines.append(f'{label}：{s.get("name", "")}｜簽章 {s.get("count", 0)} 筆｜'
                     f'簽署者 {s.get("signers", "—")}｜時間 {s.get("signed_at", "—")}｜'
                     f'狀態 {s.get("status", "—")}')
    diffs = result.get('differences') or []
    if diffs:
        lines.append('差異：' + '；'.join(diffs))
    else:
        lines.append('兩版簽章狀態相同（無差異）')
    lines.append(result.get('note', ''))
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
# DC-B1: change navigation (prev/next + minimap) — pure logic layer
# ---------------------------------------------------------------------------

MINIMAP_CHANGED = "changed"      # page has changes (colored block)
MINIMAP_UNCHANGED = "unchanged"  # page identical / no readable text


def build_change_index(changes):
    """DC-B1: build a flat navigation index from a change list.

    Args:
        changes: iterable of dicts, each with at least:
            {'page': int (0-based), 'kind': str ('added'/'removed'/'replaced'),
             'text': str (optional context line)}

    Returns a list of normalized change dicts sorted by (page, order):
        [{'index': int (1-based position in sequence), 'page': int,
          'kind': str, 'text': str}, ...]

    Raises ValueError when a page value is not a non-negative integer.
    Empty input returns an empty list (no error).
    """
    indexed = []
    for order, ch in enumerate(changes or []):
        if not isinstance(ch, dict):
            continue
        try:
            page = int(ch.get("page"))
        except (TypeError, ValueError):
            raise ValueError(f"變更 #{order + 1} 的頁碼無效：{ch.get('page')!r}")
        if page < 0:
            raise ValueError(f"變更 #{order + 1} 的頁碼不可為負數：{page}")
        indexed.append({
            "index": order + 1,
            "page": page,
            "kind": str(ch.get("kind", "") or ""),
            "text": str(ch.get("text", "") or ""),
        })
    indexed.sort(key=lambda c: (c["page"], c["index"]))
    for i, c in enumerate(indexed):
        c["index"] = i + 1  # renumber after sort so index == sequence position
    return indexed


class ChangeNavigator:
    """DC-B1: prev/next cursor over a change index (build_change_index output).

    The cursor is 0-based into the change list. ``wrap`` controls whether
    next() at the end / prev() at the start wraps around to the other side.
    """

    def __init__(self, changes, wrap=False):
        self.changes = list(changes or [])
        self.wrap = bool(wrap)
        self.pos = 0  # cursor: index of the current change (0-based)

    @property
    def total(self):
        return len(self.changes)

    @property
    def current(self):
        """The change dict at the cursor, or None when the list is empty."""
        if not self.changes:
            return None
        return self.changes[self.pos]

    @property
    def position(self):
        """1-based position of the cursor (0 when empty)."""
        return self.pos + 1 if self.changes else 0

    def next(self):
        """Advance to the next change. Returns the new current, or None when
        there is no further change (empty list, or at the last item without
        wrap)."""
        if not self.changes:
            return None
        if self.pos < len(self.changes) - 1:
            self.pos += 1
        elif self.wrap:
            self.pos = 0
        else:
            # At the last change and no wrap: nothing further to advance to.
            return None
        return self.current

    def prev(self):
        """Go back to the previous change. Returns the new current, or None
        when there is no earlier change (empty list, or at the first item
        without wrap)."""
        if not self.changes:
            return None
        if self.pos > 0:
            self.pos -= 1
        elif self.wrap:
            self.pos = len(self.changes) - 1
        else:
            # At the first change and no wrap: nothing earlier to go back to.
            return None
        return self.current

    def goto_page(self, page):
        """Jump to the FIRST change on the given 0-based page.

        Returns the current change after jumping, or None when the page has
        no changes (cursor is left unchanged in that case).
        """
        target = int(page)
        for i, ch in enumerate(self.changes):
            if ch.get("page") == target:
                self.pos = i
                return self.current
        return None

    def pages_touched(self):
        """Sorted unique page numbers that have at least one change."""
        return sorted({ch["page"] for ch in self.changes})


def build_minimap(total_pages, changes):
    """DC-B1: build the minimap — one entry per page with a changed flag.

    Args:
        total_pages: int, number of pages in the comparison (>= 0).
        changes: change list (same shape as build_change_index input).

    Returns a list of dicts, one per page (0-based):
        [{'page': int, 'status': 'changed'|'unchanged', 'count': int}, ...]

    Raises ValueError when total_pages is not a non-negative integer.
    """
    try:
        n = int(total_pages)
    except (TypeError, ValueError):
        raise ValueError(f"頁數無效：{total_pages!r}")
    if n < 0:
        raise ValueError(f"頁數不可為負數：{n}")
    counts = {}
    for ch in changes or []:
        page = int(ch.get("page", -1))
        if 0 <= page < n:
            counts[page] = counts.get(page, 0) + 1
    return [
        {"page": i,
         "status": MINIMAP_CHANGED if i in counts else MINIMAP_UNCHANGED,
         "count": counts.get(i, 0)}
        for i in range(n)
    ]


def format_minimap(minimap):
    """Render the minimap as a single-line block string (■ = changed, □ = not)."""
    if not minimap:
        return ""
    parts = []
    for cell in minimap:
        mark = "■" if cell["status"] == MINIMAP_CHANGED else "□"
        parts.append(f"{cell['page'] + 1}:{mark}")
    return " ".join(parts)


def format_navigator_state(nav):
    """Render the navigator cursor state as a user-facing line.

    Example: '變更 2/5｜第 3 頁（replaced）' or '沒有變更。' when empty.
    """
    if nav is None or not getattr(nav, "changes", None):
        return "沒有變更。"
    cur = nav.current
    kind = f"（{cur['kind']}）" if cur.get("kind") else ""
    return f"變更 {nav.position}/{nav.total}｜第 {cur['page'] + 1} 頁{kind}"
