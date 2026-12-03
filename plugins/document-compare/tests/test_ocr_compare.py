"""DC-A4 掃描件 OCR 後比較測試。

驗證純編排層（注入 mock ocr_fn，不需真實 Tesseract）：
- detect_pages_without_text() 偵測無文字層頁面（1-based；真實圖片型 PDF）
- compare_with_ocr() 四條路徑：
  1. 全數位文件 → 不觸發 OCR，直接既有 diff
  2. 單側掃描頁 → ocr_fn 僅對該側呼叫一次，OCR 後產出 diff
  3. 雙側掃描頁 → ocr_fn 各呼叫一次
  4. 有掃描頁但未提供 ocr_fn → 拋明確錯誤
- stats 填入 ocr_applied / ocr_pages
- 取消於比較前傳播（回傳 None）
"""
import sys
from pathlib import Path

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

import service  # noqa: E402


class _Cancel:
    def __init__(self):
        self._set = False

    def is_set(self):
        return self._set

    def set(self):
        self._set = True


def _make_text_pdf(tmp_path, name, text):
    import pymupdf
    path = tmp_path / name
    with pymupdf.open() as doc:
        page = doc.new_page(width=200, height=100)
        page.insert_text((20, 50), text, fontsize=12)
        doc.save(str(path))
    return str(path)


def _make_image_pdf(tmp_path, name):
    """圖片型 PDF：只有圖形、無文字層。"""
    import pymupdf
    path = tmp_path / name
    with pymupdf.open() as doc:
        page = doc.new_page(width=200, height=100)
        page.draw_rect(pymupdf.Rect(10, 10, 190, 90), color=(0, 0, 0))
        doc.save(str(path))
    return str(path)


class TestDetectPagesWithoutText:
    def test_image_only_pdf(self, tmp_path):
        path = _make_image_pdf(tmp_path, 'img.pdf')
        assert service.detect_pages_without_text(path) == [1]

    def test_text_pdf(self, tmp_path):
        path = _make_text_pdf(tmp_path, 'txt.pdf', 'hello world')
        assert service.detect_pages_without_text(path) == []


class TestCompareWithOcr:
    def test_digital_docs_no_ocr(self, tmp_path):
        a = _make_text_pdf(tmp_path, 'a.pdf', 'Version one text')
        b = _make_text_pdf(tmp_path, 'b.pdf', 'Version two text')
        ocr_calls = []

        def ocr_fn(path):
            ocr_calls.append(path)
            return path

        report = service.compare_with_ocr(a, b, _Cancel(), ocr_fn=ocr_fn)
        assert report is not None and '第 1 頁' in report
        assert ocr_calls == []  # 全數位 → 不觸發 OCR

    def test_single_scanned_side_ocr_then_diff(self, tmp_path):
        scanned = _make_image_pdf(tmp_path, 'scan.pdf')
        digital = _make_text_pdf(tmp_path, 'digital.pdf', 'Changed content here')
        ocr_calls = []

        def ocr_fn(path):
            # 模擬 OCR：產出含文字層的副本
            ocr_calls.append(path)
            return _make_text_pdf(tmp_path, f'ocr_{Path(path).stem}.pdf', 'Recognized text')

        stats = {}
        report = service.compare_with_ocr(scanned, digital, _Cancel(),
                                          stats=stats, ocr_fn=ocr_fn)
        assert report is not None and '第 1 頁' in report
        assert len(ocr_calls) == 1 and ocr_calls[0] == scanned
        assert stats['ocr_applied'] is True
        assert stats['ocr_pages'] == {'left': [1], 'right': []}

    def test_both_sides_scanned_ocr_each(self, tmp_path):
        left = _make_image_pdf(tmp_path, 'l.pdf')
        right = _make_image_pdf(tmp_path, 'r.pdf')
        ocr_calls = []

        def ocr_fn(path):
            ocr_calls.append(path)
            return _make_text_pdf(tmp_path, f'ocr_{Path(path).stem}.pdf', 'Same text')

        report = service.compare_with_ocr(left, right, _Cancel(), ocr_fn=ocr_fn)
        assert report is not None
        assert len(ocr_calls) == 2
        assert set(ocr_calls) == {left, right}

    def test_scanned_without_ocr_fn_rejected(self, tmp_path):
        scanned = _make_image_pdf(tmp_path, 'scan.pdf')
        digital = _make_text_pdf(tmp_path, 'd.pdf', 'text')
        with pytest.raises(ValueError, match='ocr_fn 未提供'):
            service.compare_with_ocr(scanned, digital, _Cancel())

    def test_ocr_fn_missing_output_rejected(self, tmp_path):
        scanned = _make_image_pdf(tmp_path, 'scan.pdf')
        digital = _make_text_pdf(tmp_path, 'd.pdf', 'text')
        with pytest.raises(RuntimeError, match='OCR 未產出檔案'):
            service.compare_with_ocr(
                scanned, digital, _Cancel(),
                ocr_fn=lambda p: str(tmp_path / 'missing.pdf'))

    def test_cancel_before_compare(self, tmp_path):
        a = _make_text_pdf(tmp_path, 'a.pdf', 'one')
        b = _make_text_pdf(tmp_path, 'b.pdf', 'two')
        cancel = _Cancel()
        cancel.set()
        assert service.compare_with_ocr(a, b, cancel) is None

    def test_invalid_input_rejected(self, tmp_path):
        with pytest.raises(ValueError, match='請選擇兩個現有 PDF'):
            service.compare_with_ocr(str(tmp_path / 'no.pdf'), str(tmp_path / 'x.pdf'), _Cancel())
