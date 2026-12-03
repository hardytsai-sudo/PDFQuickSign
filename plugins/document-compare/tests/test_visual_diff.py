"""DC-A1 視覺差異疊圖測試。

驗證：
- diff_arrays() 像素級差異遮罩（灰階/RGB、threshold 行為）
- find_change_regions() 差異區域座標正確（已知矩形 → 正確 bbox）
- min_area 過濾雜訊
- highlight_diff() 紅色高亮
- visual_diff() 端到端：兩份真實 PDF（pymupdf 產生）渲染後偵測到變更區域
"""
import sys
from pathlib import Path

import numpy as np

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from service import (
    diff_arrays, find_change_regions, highlight_diff, visual_diff,
)


class TestDiffArrays:
    def test_identical_no_diff(self):
        a = np.full((10, 10), 128, dtype=np.uint8)
        assert diff_arrays(a, a).sum() == 0

    def test_known_pixel_diff(self):
        a = np.zeros((10, 10), dtype=np.uint8)
        b = a.copy()
        b[3, 4] = 200
        mask = diff_arrays(a, b, threshold=30)
        assert mask.sum() == 1
        assert mask[3, 4] is np.True_ or mask[3, 4] == True

    def test_below_threshold_ignored(self):
        a = np.zeros((5, 5), dtype=np.uint8)
        b = a.copy()
        b[0, 0] = 20  # < 30 → 不視為差異
        assert diff_arrays(a, b, threshold=30).sum() == 0

    def test_rgb_channel_diff(self):
        a = np.zeros((4, 4, 3), dtype=np.uint8)
        b = a.copy()
        b[1, 2, 1] = 90  # 只有 G 通道差異
        mask = diff_arrays(a, b, threshold=30)
        assert mask.shape == (4, 4)
        assert mask.sum() == 1 and mask[1, 2]

    def test_shape_mismatch_raises(self):
        a = np.zeros((4, 4), dtype=np.uint8)
        b = np.zeros((5, 5), dtype=np.uint8)
        try:
            diff_arrays(a, b)
            assert False, '應拋出 ValueError'
        except ValueError:
            pass


class TestFindChangeRegions:
    def test_single_rectangle_exact_coords(self):
        mask = np.zeros((20, 20), dtype=bool)
        mask[5:8, 10:14] = True  # y 5..7, x 10..13
        regions = find_change_regions(mask)
        assert len(regions) == 1
        r = regions[0]
        assert (r['x0'], r['y0'], r['x1'], r['y1']) == (10, 5, 14, 8)
        assert r['area'] == 12

    def test_two_separate_regions(self):
        mask = np.zeros((30, 30), dtype=bool)
        mask[2:4, 2:4] = True
        mask[20:22, 25:27] = True
        regions = find_change_regions(mask)
        assert len(regions) == 2
        boxes = sorted((r['x0'], r['y0']) for r in regions)
        assert boxes == [(2, 2), (25, 20)]

    def test_diagonal_pixels_not_connected(self):
        """4-連通：對角相鄰視為兩個區域。"""
        mask = np.zeros((5, 5), dtype=bool)
        mask[0, 0] = True
        mask[1, 1] = True
        regions = find_change_regions(mask, min_area=1)
        assert len(regions) == 2

    def test_min_area_filters_noise(self):
        mask = np.zeros((10, 10), dtype=bool)
        mask[0, 0] = True          # 雜訊（area 1）
        mask[5:7, 5:9] = True      # 真實區域（area 8）
        regions = find_change_regions(mask, min_area=4)
        assert len(regions) == 1
        assert (regions[0]['x0'], regions[0]['y0']) == (5, 5)

    def test_empty_mask(self):
        assert find_change_regions(np.zeros((8, 8), dtype=bool)) == []


class TestHighlightDiff:
    def test_changed_pixels_painted_red(self):
        img = np.full((6, 6, 3), 200, dtype=np.uint8)
        mask = np.zeros((6, 6), dtype=bool)
        mask[1, 1] = True
        out = highlight_diff(img, mask)
        assert out.dtype == np.uint8
        # 差異像素變紅（R 高、G/B 低）
        r, g, b = out[1, 1]
        assert r > 200 and g < 80 and b < 80
        # 非差異像素不變
        assert tuple(out[0, 0]) == (200, 200, 200)

    def test_shape_mismatch_raises(self):
        img = np.zeros((4, 5, 3), dtype=np.uint8)
        mask = np.zeros((4, 4), dtype=bool)
        try:
            highlight_diff(img, mask)
            assert False, '應拋出 ValueError'
        except ValueError:
            pass


class TestVisualDiffEndToEnd:
    def _make_pdf(self, tmp_path, name, text):
        import pymupdf
        path = tmp_path / name
        with pymupdf.open() as doc:
            page = doc.new_page(width=200, height=100)
            page.insert_text((20, 50), text, fontsize=12)
            doc.save(str(path))
        return str(path)

    def test_identical_pages_no_regions(self, tmp_path):
        a = self._make_pdf(tmp_path, 'a.pdf', 'Hello World')
        b = self._make_pdf(tmp_path, 'b.pdf', 'Hello World')
        result = visual_diff(a, b, page_index=0, zoom=1.0)
        assert result['page'] == 1
        assert result['region_count'] == 0

    def test_changed_text_detected(self, tmp_path):
        a = self._make_pdf(tmp_path, 'a.pdf', 'Hello World')
        b = self._make_pdf(tmp_path, 'b.pdf', 'Completely Different Text Here')
        result = visual_diff(a, b, page_index=0, zoom=1.0)
        assert result['region_count'] >= 1
        # 區域座標在頁面範圍內（像素座標）
        for r in result['regions']:
            assert 0 <= r['x0'] < r['x1'] <= result['width']
            assert 0 <= r['y0'] < r['y1'] <= result['height']

    def test_renderer_injection(self):
        """renderer 注入：不需真實 PDF。"""
        base = np.zeros((16, 16, 3), dtype=np.uint8)
        changed = base.copy()
        changed[4:6, 4:6] = 255

        def renderer(page_index):
            return base, changed

        result = visual_diff(None, None, page_index=0, renderer=renderer)
        assert result['region_count'] == 1
        r = result['regions'][0]
        assert (r['x0'], r['y0'], r['x1'], r['y1']) == (4, 4, 6, 6)
