"""SM-A2 回收件比對原稿測試。

驗證 compare_returned() 複用 document-compare compare()（以 compare_fn 注入 mock），
偵測到內容差異時標註「簽後疑似改動，需人工確認」；無差異時不標註。
取消回傳 None。不重新實作比較邏輯。
"""
from pathlib import Path
import sys

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from service import compare_returned


def _fake_compare_factory(report_text, stats=None):
    def fake_compare(left, right, cancel, **kwargs):
        if kwargs.get("stats") is not None and stats:
            kwargs["stats"].update(stats)
        return report_text
    return fake_compare


class TestCompareReturned:
    def test_no_diff_not_flagged(self):
        result = compare_returned(
            r"C:\a.pdf", r"C:\b.pdf", cancel=None,
            compare_fn=_fake_compare_factory("第 1 頁\n文字相同"))
        assert result["flagged"] is False
        assert "疑似改動" not in result["note"]
        assert result["report"] == "第 1 頁\n文字相同"

    def test_diff_flagged_with_warning(self):
        stats = {"added_chars": 10, "removed_chars": 5, "unchanged_chars": 95,
                 "similarity_pct": 95.0, "pages_changed": 1, "total_pages": 2}
        result = compare_returned(
            r"C:\a.pdf", r"C:\b.pdf", cancel=None,
            compare_fn=_fake_compare_factory("第 1 頁\n+新增內容", stats=stats))
        assert result["flagged"] is True
        assert "簽後疑似改動" in result["note"]
        assert "需人工確認" in result["note"]

    def test_cancel_returns_none(self):
        def fake_compare(left, right, cancel, **kwargs):
            return None
        assert compare_returned(
            r"C:\a.pdf", r"C:\b.pdf", cancel=None,
            compare_fn=fake_compare) is None

    def test_stats_populated_on_diff(self):
        stats = {"added_chars": 3, "removed_chars": 0, "unchanged_chars": 97,
                 "similarity_pct": 97.0, "pages_changed": 1, "total_pages": 1}
        result = compare_returned(
            r"C:\a.pdf", r"C:\b.pdf", cancel=None,
            compare_fn=_fake_compare_factory("第 1 頁\n+改動", stats=stats))
        assert result["similarity_pct"] == 97.0
        assert result["pages_changed"] == 1

    def test_stats_absent_when_identical(self):
        # 無差異時 compare() 仍會填 stats（similarity 100%），flagged=False。
        stats = {"added_chars": 0, "removed_chars": 0, "unchanged_chars": 50,
                 "similarity_pct": 100.0, "pages_changed": 0, "total_pages": 1}
        result = compare_returned(
            r"C:\a.pdf", r"C:\b.pdf", cancel=None,
            compare_fn=_fake_compare_factory("第 1 頁\n文字相同", stats=stats))
        assert result["flagged"] is False
        assert result["similarity_pct"] == 100.0

    def test_error_propagates(self):
        def fake_compare(left, right, cancel, **kwargs):
            raise ValueError("請選擇兩個現有 PDF 文件。")
        try:
            compare_returned(r"C:\a.pdf", r"C:\b.pdf", cancel=None,
                             compare_fn=fake_compare)
            assert False, "應拋出 ValueError"
        except ValueError as e:
            assert "PDF" in str(e)
