"""Batch local OCR; never overwrite source or existing output."""
import os
from pathlib import Path
import shutil


def _load_explorer():
    """載入 SignatureAudit 的 explorer 模組，複用 inspect_file 邏輯。

    嘗試順序：
    1. 從 sys.path 直接 import（主程式已將開發目錄加入 path 時）
    2. 從 service.py 相對於多個候選路徑尋找 SignatureAudit/explorer.py
    """
    try:
        from signature_audit import explorer
        return explorer
    except ImportError:
        pass

    import sys
    import importlib.util

    # 候選路徑：service.py 所在位置的祖先目錄 + 常見專案結構
    here = Path(__file__).resolve()
    candidates = []
    for parent in [here.parent, *here.parents]:
        candidates.append(parent / "SignatureAudit" / "explorer.py")

    # 也嘗試從環境變數或常見安裝位置
    env_plugin_dir = os.environ.get("PDFQUICKSIGN_PLUGIN_DIR")
    if env_plugin_dir:
        candidates.insert(0, Path(env_plugin_dir) / "SignatureAudit" / "explorer.py")

    for explorer_path in candidates:
        if explorer_path.is_file():
            spec = importlib.util.spec_from_file_location("signature_audit.explorer", explorer_path)
            explorer = importlib.util.module_from_spec(spec)
            sys.modules["signature_audit"] = type(sys)("signature_audit")
            sys.modules["signature_audit.explorer"] = explorer
            spec.loader.exec_module(explorer)
            return explorer

    raise RuntimeError(
        "無法找到 SignatureAudit/explorer.py。"
        "請確認 signature-audit 外掛已安裝，或設定 PDFQUICKSIGN_PLUGIN_DIR 環境變數指向外掛開發目錄。"
    )


def check_signature_status(paths, output_dir, cancel):
    """批次檢查 PDF 簽章狀態，複用 signature-audit 的 inspect_file 邏輯。"""
    if not str(output_dir).strip():
        raise ValueError("請選擇輸出資料夾。")
    root = Path(output_dir)
    if not root.is_dir():
        raise ValueError("請選擇有效的輸出資料夾。")
    if not 1 <= len(paths) <= 100:
        raise ValueError("請選擇 1 至 100 個 PDF。")

    # 取消已設定時直接回傳空列表，不觸發 explorer 載入。
    if cancel.is_set():
        return []

    # 若 module-level 已有 explorer（測試 mock 或已載入），直接沿用；否則動態載入。
    global explorer
    if 'explorer' not in globals() or globals()['explorer'] is None:
        try:
            from signature_audit import explorer as _loaded
            explorer = _loaded
        except ImportError:
            explorer = _load_explorer()

    records = []
    for index, source in enumerate(paths):
        if cancel.is_set():
            break
        source = Path(source)
        if cancel.report:
            cancel.report({"index": index + 1, "total": len(paths), "name": source.name})
        
        try:
            # 複用 signature-audit 的 inspect_file 函數
            result = explorer.inspect_file(source)
            
            # 處理結果
            status = result.get("status", "未檢查")
            signers = result.get("signers", "—")
            signed_at = result.get("signed_at", "—")
            count = result.get("count", 0)
            verification = result.get("verification", "未執行")
            
            # 根據簽章狀態產生簡短摘要
            if count > 0:
                summary = f"已簽章 ({count} 個)"
            elif status == "未簽署":
                summary = "未簽章"
            else:
                summary = f"異常: {status}"
            
            records.append((source.name, summary))
        except Exception as exc:
            records.append((source.name, f"檢查失敗: {str(exc)}"))
    
    return records


def extract_page_texts(pdf_path, extractor=None):
    """Extract per-page text from an OCR'd PDF.

    Returns a list of strings (page 0 first). ``extractor`` is injectable for
    tests: callable(pdf_path) -> list[str]. Uses PyMuPDF by default.
    """
    if extractor is not None:
        return [str(t or '') for t in extractor(pdf_path)]
    import pymupdf
    with pymupdf.open(pdf_path) as doc:
        return [page.get_text() for page in doc]


def export_ocr_txt(pages_text, output_path):
    """Write per-page OCR text as plain text with page separators."""
    lines = []
    for number, text in enumerate(pages_text or [], start=1):
        lines.append(f'=== 第 {number} 頁 ===')
        lines.append(str(text or '').rstrip())
        lines.append('')
    Path(output_path).write_text('\n'.join(lines), encoding='utf-8')
    return str(output_path)


def export_ocr_docx(pages_text, output_path):
    """Write per-page OCR text as a DOCX (heading per page + paragraphs)."""
    from docx import Document
    doc = Document()
    for number, text in enumerate(pages_text or [], start=1):
        doc.add_heading(f'第 {number} 頁', level=1)
        for paragraph in str(text or '').splitlines():
            if paragraph.strip():
                doc.add_paragraph(paragraph)
    doc.save(str(output_path))
    return str(output_path)


def export_ocr_xlsx(pages_text, output_path):
    """Write per-page OCR text as an XLSX (one sheet 'OCR', columns 頁/文字)."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = 'OCR'
    ws.append(['頁', '文字'])
    for number, text in enumerate(pages_text or [], start=1):
        # Excel cell limit is 32767 chars; split long pages across rows.
        content = str(text or '')
        chunk_size = 30000
        for offset in range(0, max(len(content), 1), chunk_size):
            ws.append([number if offset == 0 else '', content[offset:offset + chunk_size]])
    wb.save(str(output_path))
    return str(output_path)


# ---------------------------------------------------------------------------
# BT-A2: batch watermark (text / image)
# ---------------------------------------------------------------------------

WATERMARK_POSITIONS = (
    'top_left', 'top_center', 'top_right',
    'middle_left', 'center', 'middle_right',
    'bottom_left', 'bottom_center', 'bottom_right',
)


def _watermark_point(page_rect, position, text_w=0, text_h=0):
    """Anchor point (x, y baseline) for a nine-grid watermark position.

    Margins are 50 PDF points from the page edges. Returns (x, y).
    """
    if position not in WATERMARK_POSITIONS:
        raise ValueError(f'不支援的水印位置：{position}（可選 {", ".join(WATERMARK_POSITIONS)}）')
    margin = 50.0
    w, h = page_rect.width, page_rect.height
    col = position.split('_')[1] if '_' in position else 'center'
    row = position.split('_')[0] if '_' in position else 'middle'
    # x
    if col == 'left':
        x = margin
    elif col == 'right':
        x = w - margin - text_w
    else:
        x = (w - text_w) / 2
    # y (baseline)
    if row == 'top':
        y = margin + text_h
    elif row == 'bottom':
        y = h - margin
    else:
        y = h / 2
    return x, y


def watermark_text_page(doc, page_index, text, font_size=24, position='center',
                        opacity=0.3, angle=45):
    """Draw one text watermark on a page (in place on the open doc).

    Args:
        doc: open pymupdf Document; page_index 0-based.
        text: watermark string (must be non-empty ASCII/CJK renderable by base14).
        font_size: point size.
        position: one of WATERMARK_POSITIONS.
        opacity: 0..1 (lower = fainter).
        angle: rotation in degrees around the anchor point.

    Returns the drawn (x, y) anchor for verification.
    """
    import math
    import pymupdf
    if not str(text or '').strip():
        raise ValueError('水印內容不能為空。')
    font_size = float(font_size)
    if not 1 <= font_size <= 300:
        raise ValueError('字型大小須在 1–300 點之間。')
    opacity = float(opacity)
    if not 0 < opacity <= 1:
        raise ValueError('透明度須在 0–1 之間（0 為完全透明）。')
    angle = float(angle) % 360

    page = doc[page_index]
    text_w = pymupdf.get_text_length(str(text), fontsize=font_size)
    text_h = font_size
    x, y = _watermark_point(page.rect, position, text_w, text_h)
    if angle:
        rad = math.radians(angle)
        # Pivot at the text center so rotation stays within page bounds.
        cx, cy = x + text_w / 2, y - font_size / 2
        morph = (pymupdf.Point(cx, cy), pymupdf.Matrix(math.cos(rad), math.sin(rad),
                                                        -math.sin(rad), math.cos(rad), 0, 0))
        page.insert_text((x, y), str(text), fontsize=font_size,
                         stroke_opacity=opacity, fill_opacity=opacity,
                         morph=morph, color=(0.2, 0.2, 0.2))
    else:
        page.insert_text((x, y), str(text), fontsize=font_size,
                         stroke_opacity=opacity, fill_opacity=opacity,
                         color=(0.2, 0.2, 0.2))
    return x, y


def watermark_image_page(doc, page_index, image_path, scale=0.5, position='center',
                         opacity=0.3):
    """Draw one PNG/JPEG image watermark on a page (in place on the open doc).

    Args:
        scale: fraction of page width for the watermark width (0..1].
        position: one of WATERMARK_POSITIONS.

    Returns the drawn rect as (x, y, w, h) for verification.
    """
    import pymupdf
    from pathlib import Path
    image_path = Path(image_path)
    if not image_path.is_file():
        raise ValueError('找不到水印圖片檔案。')
    scale = float(scale)
    if not 0 < scale <= 1:
        raise ValueError('縮放比例須在 0–1 之間。')
    opacity = float(opacity)
    if not 0 < opacity <= 1:
        raise ValueError('透明度須在 0–1 之間（0 為完全透明）。')

    page = doc[page_index]
    pic = pymupdf.Pixmap(str(image_path))
    target_w = page.rect.width * scale
    target_h = target_w * pic.height / pic.width
    w, h = target_w, target_h
    x, y = _watermark_point(page.rect, position, w, h)
    # _watermark_point returns a text baseline; for images treat it as top-left.
    rect = pymupdf.Rect(x, y - h / 2 if position in ('center', 'middle_left', 'middle_right') else y,
                        x + w, (y - h / 2 if position in ('center', 'middle_left', 'middle_right') else y) + h)
    page.insert_image(rect, filename=str(image_path), overlay=True, alpha=1.0 - opacity)
    return (rect.x0, rect.y0, rect.width, rect.height)


def apply_watermark(paths, output_dir, cancel, kind='text', text='CONFIDENTIAL',
                    font_size=24, position='center', opacity=0.3, angle=45,
                    image_path=None, image_scale=0.5):
    """BT-A2: batch-apply a watermark to every page of each PDF.

    Writes new files `<stem>_WM[_N].pdf` next to output_dir (never overwrites);
    the sources are never modified. Cooperative cancellation via ``cancel``;
    per-file progress via cancel.report when available.

    Args:
        kind: 'text' or 'image'.
        text/font_size/angle: text watermark parameters.
        image_path/image_scale: image watermark parameters (PNG/JPEG).

    Returns a list of (source_name, status) records like run_ocr().
    """
    if not str(output_dir).strip():
        raise ValueError('請選擇輸出資料夾。')
    root = Path(output_dir)
    if not root.is_dir():
        raise ValueError('請選擇有效的輸出資料夾。')
    if not 1 <= len(paths) <= 100:
        raise ValueError('請選擇 1 至 100 個 PDF。')
    kind = (kind or 'text').lower()
    if kind not in ('text', 'image'):
        raise ValueError('水印類型須為 text 或 image。')
    if kind == 'image' and not image_path:
        raise ValueError('圖片水印需指定 image_path。')

    records = []
    for index, source in enumerate(paths):
        if cancel.is_set():
            break
        source = Path(source)
        if hasattr(cancel, 'report'):
            cancel.report({'index': index + 1, 'total': len(paths), 'name': source.name})
        try:
            import pymupdf
            with pymupdf.open(str(source)) as doc:
                if doc.needs_pass:
                    raise ValueError('加密 PDF 請先解鎖。')
                for page_index in range(len(doc)):
                    if cancel.is_set():
                        break
                    if kind == 'text':
                        watermark_text_page(doc, page_index, text, font_size=font_size,
                                            position=position, opacity=opacity, angle=angle)
                    else:
                        watermark_image_page(doc, page_index, image_path, scale=image_scale,
                                             position=position, opacity=opacity)
                buf = doc.tobytes(garbage=3, deflate=True)
            for number in range(1, 1000):
                suffix = '' if number == 1 else f'_{number}'
                target = root / (source.stem + '_WM' + suffix + '.pdf')
                try:
                    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    break
                except FileExistsError:
                    continue
            else:
                raise RuntimeError('無法建立不重複的輸出檔名。')
            with os.fdopen(fd, 'wb') as out:
                out.write(buf)
            records.append((source.name, '完成：' + str(target)))
        except Exception as exc:
            records.append((source.name, '失敗：' + str(exc)))
    return records


OCR_FORMATS = ('pdf', 'docx', 'xlsx', 'txt')


def _default_ocr_engine(source):
    """Build the default OCR engine from the host's formal service contract.

    The host must expose an OCR capability that, given a source PDF path,
    returns an object with:
      * ``.ocr(language)`` -> dict containing at least ``pages_recognized``
      * ``.current``       -> path of the OCR'd (searchable) PDF
      * ``.close()``       -> release resources

    This is resolved lazily so the plugin can be imported and its pure logic
    tested without the host present. When the host has not registered a
    formal OCR service, a clear error is raised instead of silently falling
    back to a private main-window method.
    """
    try:
        from document_workspace import Workspace  # host-provided, optional
    except ImportError as exc:
        raise RuntimeError(
            '批次 OCR 需要宿主提供正式 OCR 服務（ocr_engine）。'
            '目前環境未載入 document_workspace.Workspace；請由宿主注入 ocr_engine，'
            '或確認主程式已提供 OCR 能力。'
        ) from exc
    return Workspace(source)


def run_ocr(paths, output_dir, cancel, fmt='pdf', ocr_engine=None):
    if not str(output_dir).strip():raise ValueError('請選擇輸出資料夾。')
    root=Path(output_dir)
    if not root.is_dir():raise ValueError('請選擇有效的輸出資料夾。')
    if not 1<=len(paths)<=100:raise ValueError('請選擇 1 至 100 個 PDF。')
    fmt=(fmt or 'pdf').lower()
    if fmt not in OCR_FORMATS:raise ValueError(f'不支援的輸出格式：{fmt}（可選 {", ".join(OCR_FORMATS)}）')
    records=[]
    for index, source in enumerate(paths):
        if cancel.is_set():break
        source=Path(source);workspace=None
        if hasattr(cancel,'report'):cancel.report({'index':index+1,'total':len(paths),'name':source.name})
        try:
            workspace=ocr_engine(source) if ocr_engine is not None else _default_ocr_engine(source)
            result=workspace.ocr('chi_tra+eng')
            if not result.get('pages_recognized'):
                records.append((source.name,'沒有新增可辨識文字'));continue
            if cancel.is_set():break
            for number in range(1,1000):
                suffix='' if number==1 else f'_{number}'
                target=root/(source.stem+'_OCR'+suffix+f'.{fmt}')
                try: fd=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);break
                except FileExistsError:continue
            else:raise RuntimeError('無法建立不重複的輸出檔名。')
            try:
                if fmt=='pdf':
                    with os.fdopen(fd,'wb') as out, open(workspace.current,'rb') as src:shutil.copyfileobj(src,out)
                else:
                    # 佔位檔僅用於 O_EXCL 預留檔名；export_* 以 'wb' 覆寫，
                    # 先移除佔位避免 Windows 上句柄/鎖衝突（WinError 32）。
                    os.close(fd)
                    target.unlink(missing_ok=True)
                    pages_text=extract_page_texts(workspace.current)
                    if fmt=='txt':export_ocr_txt(pages_text,target)
                    elif fmt=='docx':export_ocr_docx(pages_text,target)
                    else:export_ocr_xlsx(pages_text,target)
            except Exception:
                target.unlink(missing_ok=True);raise
            records.append((source.name,'完成：'+str(target)))
        except Exception as exc:
            records.append((source.name,'失敗：'+str(exc)))
        finally:
            if workspace:workspace.close()
    return records
