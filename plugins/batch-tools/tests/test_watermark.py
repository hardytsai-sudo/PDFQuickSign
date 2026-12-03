"""BT-A2 批次加水印測試。

以真實 PDF + PNG 驗證：
- 文字水印：頁數不變、可開啟、含水印文字、九宮格位置/旋轉/透明度參數
- 圖片水印：頁數不變、可開啟、頁面含嵌入圖片
- 輸出新檔不覆寫原檔（O_EXCL + _N 遞增）；原檔 SHA-256 不變
- 合作式取消；逐檔進度回報
- 參數驗證（空文字、非法位置/透明度/縮放、加密 PDF、缺 image_path）
"""
import hashlib
import sys
from pathlib import Path

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

import service  # noqa: E402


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


def _make_pdf(tmp_path, name='a.pdf', pages=2, text='hello'):
    import pymupdf
    path = tmp_path / name
    with pymupdf.open() as doc:
        for _ in range(pages):
            page = doc.new_page(width=300, height=200)
            page.insert_text((30, 100), text, fontsize=12)
        doc.save(str(path))
    return str(path)


def _make_png(tmp_path, name='wm.png'):
    from PIL import Image
    path = tmp_path / name
    Image.new('RGB', (40, 20), (255, 0, 0)).save(str(path))
    return str(path)


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class TestWatermarkTextPage:
    def test_draws_text_on_page(self, tmp_path):
        import pymupdf
        src = _make_pdf(tmp_path, pages=1)
        with pymupdf.open(src) as doc:
            service.watermark_text_page(doc, 0, 'CONFIDENTIAL', font_size=24,
                                        position='center', opacity=0.3, angle=45)
            buf = doc.tobytes()
        out = tmp_path / 'out.pdf'
        out.write_bytes(buf)
        with pymupdf.open(str(out)) as doc:
            assert len(doc) == 1
            assert 'CONFIDENTIAL' in doc[0].get_text()

    def test_all_nine_positions_valid(self, tmp_path):
        import pymupdf
        src = _make_pdf(tmp_path)
        with pymupdf.open(src) as doc:
            for pos in service.WATERMARK_POSITIONS:
                x, y = service.watermark_text_page(doc, 0, 'WM', position=pos)
                assert 0 <= x < 300 and 0 <= y < 200

    def test_empty_text_rejected(self, tmp_path):
        import pymupdf
        src = _make_pdf(tmp_path)
        with pymupdf.open(src) as doc:
            with pytest.raises(ValueError, match='不能為空'):
                service.watermark_text_page(doc, 0, '   ')

    def test_invalid_position_rejected(self, tmp_path):
        import pymupdf
        src = _make_pdf(tmp_path)
        with pymupdf.open(src) as doc:
            with pytest.raises(ValueError, match='位置'):
                service.watermark_text_page(doc, 0, 'WM', position='nowhere')

    def test_invalid_opacity_rejected(self, tmp_path):
        import pymupdf
        src = _make_pdf(tmp_path)
        with pymupdf.open(src) as doc:
            with pytest.raises(ValueError, match='透明度'):
                service.watermark_text_page(doc, 0, 'WM', opacity=0)

    def test_invalid_font_size_rejected(self, tmp_path):
        import pymupdf
        src = _make_pdf(tmp_path)
        with pymupdf.open(src) as doc:
            with pytest.raises(ValueError, match='字型大小'):
                service.watermark_text_page(doc, 0, 'WM', font_size=0)


class TestWatermarkImagePage:
    def test_draws_image_on_page(self, tmp_path):
        import pymupdf
        src = _make_pdf(tmp_path, pages=1)
        png = _make_png(tmp_path)
        with pymupdf.open(src) as doc:
            rect = service.watermark_image_page(doc, 0, png, scale=0.5, position='center')
            buf = doc.tobytes()
        out = tmp_path / 'out.pdf'
        out.write_bytes(buf)
        with pymupdf.open(str(out)) as doc:
            assert len(doc) == 1
            # 頁面應含嵌入圖片
            assert len(doc[0].get_images()) >= 1
        assert rect[2] > 0 and rect[3] > 0

    def test_missing_image_rejected(self, tmp_path):
        import pymupdf
        src = _make_pdf(tmp_path)
        with pymupdf.open(src) as doc:
            with pytest.raises(ValueError, match='找不到'):
                service.watermark_image_page(doc, 0, str(tmp_path / 'nope.png'))

    def test_invalid_scale_rejected(self, tmp_path):
        import pymupdf
        src = _make_pdf(tmp_path)
        png = _make_png(tmp_path)
        with pymupdf.open(src) as doc:
            with pytest.raises(ValueError, match='縮放'):
                service.watermark_image_page(doc, 0, png, scale=2.0)


class TestApplyWatermarkBatch:
    def test_text_batch_page_count_preserved(self, tmp_path):
        import pymupdf
        a = _make_pdf(tmp_path, 'a.pdf', pages=3)
        b = _make_pdf(tmp_path, 'b.pdf', pages=2)
        records = service.apply_watermark([a, b], str(tmp_path), _Cancel(),
                                          kind='text', text='X', position='center')
        assert len(records) == 2
        for name, status in records:
            assert status.startswith('完成'), status
        with pymupdf.open(str(tmp_path / 'a_WM.pdf')) as doc:
            assert len(doc) == 3
            assert 'X' in doc[0].get_text()
        with pymupdf.open(str(tmp_path / 'b_WM.pdf')) as doc:
            assert len(doc) == 2

    def test_image_batch(self, tmp_path):
        import pymupdf
        a = _make_pdf(tmp_path, 'a.pdf', pages=1)
        png = _make_png(tmp_path)
        records = service.apply_watermark([a], str(tmp_path), _Cancel(),
                                          kind='image', image_path=png, image_scale=0.4)
        assert records[0][1].startswith('完成'), records[0][1]
        with pymupdf.open(str(tmp_path / 'a_WM.pdf')) as doc:
            assert len(doc) == 1
            assert len(doc[0].get_images()) >= 1

    def test_source_unmodified(self, tmp_path):
        a = _make_pdf(tmp_path)
        before = _sha(a)
        service.apply_watermark([a], str(tmp_path), _Cancel(), kind='text', text='WM')
        assert _sha(a) == before

    def test_no_overwrite_existing_output(self, tmp_path):
        a = _make_pdf(tmp_path)
        (tmp_path / 'a_WM.pdf').write_bytes(b'existing')
        records = service.apply_watermark([a], str(tmp_path), _Cancel(), kind='text', text='WM')
        assert records[0][1].startswith('完成'), records[0][1]
        assert (tmp_path / 'a_WM.pdf').read_bytes() == b'existing'
        assert (tmp_path / 'a_WM_2.pdf').exists()

    def test_cancel_before_start(self, tmp_path):
        a = _make_pdf(tmp_path)
        cancel = _Cancel()
        cancel.set()
        assert service.apply_watermark([a], str(tmp_path), cancel) == []
        assert not (tmp_path / 'a_WM.pdf').exists()

    def test_progress_reported(self, tmp_path):
        a = _make_pdf(tmp_path, 'a.pdf')
        b = _make_pdf(tmp_path, 'b.pdf')
        cancel = _Cancel()
        service.apply_watermark([a, b], str(tmp_path), cancel, kind='text', text='WM')
        assert len(cancel.reports) == 2
        assert cancel.reports[0]['index'] == 1 and cancel.reports[0]['total'] == 2

    def test_invalid_kind_rejected(self, tmp_path):
        a = _make_pdf(tmp_path)
        with pytest.raises(ValueError, match='水印類型'):
            service.apply_watermark([a], str(tmp_path), _Cancel(), kind='sticker')

    def test_image_kind_requires_path(self, tmp_path):
        a = _make_pdf(tmp_path)
        with pytest.raises(ValueError, match='image_path'):
            service.apply_watermark([a], str(tmp_path), _Cancel(), kind='image')

    def test_missing_source_recorded_as_failure(self, tmp_path):
        records = service.apply_watermark([str(tmp_path / 'nope.pdf')], str(tmp_path),
                                          _Cancel(), kind='text', text='WM')
        assert len(records) == 1
        assert records[0][1].startswith('失敗'), records[0][1]

    def test_encrypted_pdf_recorded_as_failure(self, tmp_path):
        import pymupdf
        enc = tmp_path / 'enc.pdf'
        with pymupdf.open() as doc:
            page = doc.new_page(width=200, height=100)
            page.insert_text((20, 50), 'x', fontsize=12)
            # pymupdf 1.28.x: PDF_ENCRYPT_RC4_40 == 2 (verified needs_pass=1)
            doc.save(str(enc), encryption=2, owner_pw='o', user_pw='u')
        records = service.apply_watermark([str(enc)], str(tmp_path), _Cancel(),
                                          kind='text', text='WM')
        assert records[0][1].startswith('失敗'), records[0][1]
