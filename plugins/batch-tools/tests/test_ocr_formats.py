"""BT-A4 批次 OCR 輸出格式選擇測試。

驗證純組裝層（export_ocr_txt/docx/xlsx、extract_page_texts）與
run_ocr(fmt=...) 四格式分派：
- TXT/DOCX/XLSX 各產出有效檔案且內容可讀回
- PDF 格式維持既有行為（複製 OCR 後 PDF）
- 不覆寫既有輸出檔（O_EXCL 模式 + _N 遞增）
- 非法格式拒絕；取消於開始前回傳空
mock document_workspace.Workspace，不需真實 Tesseract。
"""
import sys
import types
from pathlib import Path

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

import service  # noqa: E402


PAGES = ['第一頁文字', '第二頁文字']


class _Cancel:
    def __init__(self):
        self._set = False
        self.reports = []

    def is_set(self):
        return self._set

    def set(self):
        self._set = True

    def report(self, info):
        self.reports.append(info)


def _mock_engine(tmp_path, ocr_pdf_name='ocr_out.pdf'):
    """建立注入式 OCR engine：回傳含 .current / .ocr() / .close() 的物件。

    current 指向含逐頁文字層的小型 PDF（模擬宿主 OCR 引擎輸出）。
    """
    import pymupdf

    ocr_pdf = tmp_path / ocr_pdf_name
    with pymupdf.open() as doc:
        for text in PAGES:
            page = doc.new_page(width=200, height=100)
            # CID 字型 china-t（內建、無需外部 TTF）才能寫入中文字層。
            page.insert_text((20, 50), text, fontsize=12, fontname='china-t')
        doc.save(str(ocr_pdf))

    class _WS:
        def __init__(self, source):
            self.current = str(ocr_pdf)

        def ocr(self, language='eng', engine='local'):
            return {'pages_recognized': len(PAGES), 'engine': engine}

        def close(self):
            pass

    def _engine(source):
        return _WS(source)

    return _engine, ocr_pdf


class TestExportTxt:
    def test_writes_pages_with_separators(self, tmp_path):
        target = tmp_path / 'out.txt'
        service.export_ocr_txt(PAGES, target)
        text = target.read_text(encoding='utf-8')
        assert '=== 第 1 頁 ===' in text
        assert '=== 第 2 頁 ===' in text
        assert '第一頁文字' in text and '第二頁文字' in text

    def test_empty_pages(self, tmp_path):
        target = tmp_path / 'out.txt'
        service.export_ocr_txt([], target)
        assert target.exists()


class TestExportDocx:
    def test_writes_readable_docx(self, tmp_path):
        from docx import Document
        target = tmp_path / 'out.docx'
        service.export_ocr_docx(PAGES, target)
        doc = Document(str(target))
        text = '\n'.join(p.text for p in doc.paragraphs)
        assert '第 1 頁' in text and '第 2 頁' in text
        assert '第一頁文字' in text and '第二頁文字' in text


class TestExportXlsx:
    def test_writes_readable_xlsx(self, tmp_path):
        from openpyxl import load_workbook
        target = tmp_path / 'out.xlsx'
        service.export_ocr_xlsx(PAGES, target)
        wb = load_workbook(str(target))
        ws = wb.active
        assert ws.title == 'OCR'
        header = [c.value for c in ws[1]]
        assert header == ['頁', '文字']
        values = [str(c.value) for row in ws.iter_rows(min_row=2) for c in row]
        assert '1' in values and '2' in values
        assert '第一頁文字' in values and '第二頁文字' in values


class TestExtractPageTexts:
    def test_injected_extractor(self):
        result = service.extract_page_texts('fake.pdf', extractor=lambda p: PAGES)
        assert result == PAGES

    def test_real_pdf_extraction(self, tmp_path):
        import pymupdf
        path = tmp_path / 'x.pdf'
        with pymupdf.open() as doc:
            page = doc.new_page(width=200, height=100)
            page.insert_text((20, 50), 'hello world', fontsize=12)
            doc.save(str(path))
        result = service.extract_page_texts(str(path))
        assert len(result) == 1
        assert 'hello world' in result[0]


class TestRunOcrFormats:
    def test_txt_format_produces_file(self, tmp_path):
        engine, _ = _mock_engine(tmp_path)
        cancel = _Cancel()
        records = service.run_ocr(['a.pdf'], str(tmp_path), cancel, fmt='txt', ocr_engine=engine)
        assert len(records) == 1 and records[0][0] == 'a.pdf'
        assert '完成' in records[0][1]
        out = tmp_path / 'a_OCR.txt'
        assert out.exists()
        assert '第一頁文字' in out.read_text(encoding='utf-8')

    def test_docx_format_produces_file(self, tmp_path):
        engine, _ = _mock_engine(tmp_path)
        records = service.run_ocr(['a.pdf'], str(tmp_path), _Cancel(), fmt='docx', ocr_engine=engine)
        assert '完成' in records[0][1]
        from docx import Document
        text = '\n'.join(p.text for p in Document(str(tmp_path / 'a_OCR.docx')).paragraphs)
        assert '第一頁文字' in text

    def test_xlsx_format_produces_file(self, tmp_path):
        engine, _ = _mock_engine(tmp_path)
        records = service.run_ocr(['a.pdf'], str(tmp_path), _Cancel(), fmt='xlsx', ocr_engine=engine)
        assert '完成' in records[0][1]
        from openpyxl import load_workbook
        ws = load_workbook(str(tmp_path / 'a_OCR.xlsx')).active
        values = [str(c.value or '') for row in ws.iter_rows(min_row=2) for c in row]
        assert any('第一頁文字' in v for v in values)

    def test_pdf_format_keeps_existing_behavior(self, tmp_path):
        engine, ocr_pdf = _mock_engine(tmp_path)
        records = service.run_ocr(['a.pdf'], str(tmp_path), _Cancel(), fmt='pdf', ocr_engine=engine)
        assert '完成' in records[0][1]
        out = tmp_path / 'a_OCR.pdf'
        assert out.exists()
        # PDF 格式為 byte copy：與 mock OCR 輸出相同
        assert out.read_bytes() == ocr_pdf.read_bytes()

    def test_invalid_format_rejected(self, tmp_path):
        with pytest.raises(ValueError, match='不支援的輸出格式'):
            service.run_ocr(['a.pdf'], str(tmp_path), _Cancel(), fmt='odt')

    def test_cancel_before_start_returns_empty(self, tmp_path):
        cancel = _Cancel()
        cancel.set()
        assert service.run_ocr(['a.pdf'], str(tmp_path), cancel) == []

    def test_no_overwrite_existing_output(self, tmp_path):
        engine, _ = _mock_engine(tmp_path)
        (tmp_path / 'a_OCR.txt').write_text('existing', encoding='utf-8')
        records = service.run_ocr(['a.pdf'], str(tmp_path), _Cancel(), fmt='txt', ocr_engine=engine)
        assert '完成' in records[0][1]
        # 既有檔不被覆寫，遞增為 a_OCR_2.txt
        assert (tmp_path / 'a_OCR.txt').read_text(encoding='utf-8') == 'existing'
        assert (tmp_path / 'a_OCR_2.txt').exists()

    def test_progress_reported(self, tmp_path):
        engine, _ = _mock_engine(tmp_path)
        cancel = _Cancel()
        service.run_ocr(['a.pdf', 'b.pdf'], str(tmp_path), cancel, fmt='txt', ocr_engine=engine)
        assert len(cancel.reports) == 2
        assert cancel.reports[0]['index'] == 1 and cancel.reports[0]['total'] == 2
