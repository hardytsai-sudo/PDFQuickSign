"""DC-A3 報告匯出（HTML/PDF）測試。

驗證 export_report_html / export_report_pdf / export_report 產出檔案可開啟、
含統計數字與 diff 文字，檔名含兩原檔名與時間戳。不依賴真實 PDF 比對流程
（report/stats 直接以已知值注入）。
"""
from pathlib import Path
import sys

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from service import (
    build_report_filename, export_report, export_report_html, export_report_pdf,
)

REPORT = "第 1 頁\n文字相同\n\n第 2 頁\n--- 原稿\n+++ 比較文件\n-舊內容\n+新內容"
STATS = {'added_chars': 3, 'removed_chars': 3, 'unchanged_chars': 4,
         'similarity_pct': 50.0, 'pages_changed': 1, 'total_pages': 2}


class TestFilename:
    def test_contains_both_names_and_timestamp(self):
        name = build_report_filename("合約A.pdf", "合約B.pdf", fmt="html")
        assert "合約A" in name and "合約B" in name
        assert name.endswith(".html")
        # 時間戳格式 YYYYMMDD_HHMMSS
        import re
        assert re.search(r"_\d{8}_\d{6}\.html$", name)

    def test_sanitizes_unsafe_chars(self):
        name = build_report_filename("a/b:c*d.pdf", "e?f.pdf", fmt="pdf")
        assert "/" not in name and ":" not in name and "*" not in name
        assert name.endswith(".pdf")


class TestHtmlExport:
    def test_writes_valid_html_with_stats(self, tmp_path):
        out = export_report_html(REPORT, STATS, "left.pdf", "right.pdf",
                                 tmp_path / "r.html")
        text = out.read_text(encoding="utf-8")
        assert "<!DOCTYPE html>" in text
        assert "文件比較報告" in text
        # 統計數字必須出現
        assert "新增 3 字元" in text
        assert "相似度 50.0%" in text
        assert "有變更頁數 1/2" in text
        # diff 內容（HTML escape 後）
        assert "舊內容" in text and "新內容" in text

    def test_escapes_html_in_report(self, tmp_path):
        out = export_report_html("<script>alert(1)</script>", None,
                                 "a.pdf", "b.pdf", tmp_path / "r.html")
        text = out.read_text(encoding="utf-8")
        assert "<script>" not in text
        assert "&lt;script&gt;" in text

    def test_no_stats_omits_block(self, tmp_path):
        out = export_report_html(REPORT, None, "a.pdf", "b.pdf", tmp_path / "r.html")
        text = out.read_text(encoding="utf-8")
        assert 'class="stats"' not in text


class TestPdfExport:
    def test_writes_openable_pdf_with_stats(self, tmp_path):
        out = export_report_pdf(REPORT, STATS, "left.pdf", "right.pdf",
                                tmp_path / "r.pdf")
        assert out.is_file() and out.stat().st_size > 0
        import pymupdf
        with pymupdf.open(str(out)) as doc:
            assert len(doc) >= 1
            full = "\n".join(p.get_text() for p in doc)
            assert "文件比較報告" in full
            # ReportLab CID font 輸出：統計數字應可抽取
            assert "50.0" in full or "50" in full

    def test_unified_entry_dispatches_pdf(self, tmp_path):
        out = export_report(REPORT, STATS, "a.pdf", "b.pdf", tmp_path / "r.pdf")
        assert out.suffix == ".pdf" and out.is_file()


class TestUnifiedEntry:
    def test_dispatches_html(self, tmp_path):
        out = export_report(REPORT, STATS, "a.pdf", "b.pdf", tmp_path / "r.html")
        assert out.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")

    def test_rejects_unknown_ext(self, tmp_path):
        import pytest
        with pytest.raises(ValueError):
            export_report(REPORT, STATS, "a.pdf", "b.pdf", tmp_path / "r.txt")
