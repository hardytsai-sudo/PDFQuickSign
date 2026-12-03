"""SA-A1 批次盤點彙總 service 測試。

驗證 scan_folder / summarize / filter_rows / export_csv 的正確性，
使用 inspect_fn 參數注入 mock，不依賴真實 explorer 載入。
"""
import csv
import threading
from pathlib import Path
import sys

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from service import scan_folder, summarize, filter_rows, export_csv


class FakeCancel:
    def __init__(self, pre_set=False):
        self._event = threading.Event()
        if pre_set:
            self._event.set()
        self.report = None

    def is_set(self):
        return self._event.is_set()

    def set(self):
        self._event.set()


def _fake_inspect_factory():
    """回傳一個 mock inspect_file，依副檔名決定結果。"""
    def fake_inspect(path):
        path = Path(path)
        base = {"path": str(path), "name": path.name,
                "status": "未簽署", "signers": "—", "signed_at": "—",
                "count": 0, "verification": "不適用"}
        if path.name == "signed.pdf":
            return dict(base, status="已簽署（未驗證）", signers="Alice",
                        signed_at="2026-01-01 10:00", count=1,
                        verification="未驗證")
        if path.name == "broken.pdf":
            return dict(base, status="讀取異常", verification="無法檢查")
        return base
    return fake_inspect


class TestScanFolder:
    def test_scans_allowed_file_types(self, tmp_path):
        (tmp_path / 'a.pdf').write_bytes(b'%PDF-1.4')
        (tmp_path / 'b.pdf').write_bytes(b'%PDF-1.4')
        (tmp_path / 'notes.txt').write_text('ignore me')  # .txt is in ALLOWED_TYPES
        (tmp_path / 'skip.exe').write_bytes(b'MZ')        # not allowed
        results = scan_folder(str(tmp_path), cancel=FakeCancel(),
                              inspect_fn=_fake_inspect_factory())
        names = sorted(r['name'] for r in results)
        assert names == ['a.pdf', 'b.pdf', 'notes.txt']

    def test_invalid_folder_raises(self, tmp_path):
        bad = tmp_path / "does_not_exist"
        try:
            scan_folder(str(bad), cancel=FakeCancel(),
                        inspect_fn=_fake_inspect_factory())
            assert False, "Expected ValueError"
        except ValueError as exc:
            assert "有效的資料夾" in str(exc)

    def test_cancel_returns_partial(self, tmp_path):
        for i in range(5):
            (tmp_path / f'f{i}.pdf').write_bytes(b'%PDF-1.4')
        cancel = FakeCancel(pre_set=True)
        results = scan_folder(str(tmp_path), cancel=cancel,
                              inspect_fn=_fake_inspect_factory())
        assert results == []

    def test_progress_report_called(self, tmp_path):
        (tmp_path / 'a.pdf').write_bytes(b'%PDF-1.4')
        (tmp_path / 'b.pdf').write_bytes(b'%PDF-1.4')
        cancel = FakeCancel()
        reported = []
        cancel.report = lambda v: reported.append(v)
        scan_folder(str(tmp_path), cancel=cancel,
                    inspect_fn=_fake_inspect_factory())
        assert len(reported) == 2
        assert reported[0]["index"] == 1
        assert reported[0]["name"] in ("a.pdf", "b.pdf")

    def test_source_files_not_modified(self, tmp_path):
        pdf = tmp_path / 'doc.pdf'
        pdf.write_bytes(b'%PDF-1.4\noriginal')
        before = pdf.read_bytes()
        scan_folder(str(tmp_path), cancel=FakeCancel(),
                    inspect_fn=_fake_inspect_factory())
        assert pdf.read_bytes() == before


class TestSummarize:
    def _rows(self):
        return [
            {"name": "signed.pdf", "status": "已簽署（未驗證）", "count": 1},
            {"name": "unsigned.pdf", "status": "未簽署", "count": 0},
            {"name": "broken.pdf", "status": "讀取異常", "count": 0},
        ]

    def test_empty_rows(self):
        stats = summarize([])
        assert stats["total"] == 0
        assert stats["signed"] == 0

    def test_counts(self):
        stats = summarize(self._rows())
        assert stats["total"] == 3
        assert stats["signed"] == 1
        assert stats["unsigned"] == 1
        assert stats["needs_review"] == 1
        assert stats["errors"] == 1
        assert stats["total_signatures"] == 1


class TestFilterRows:
    def _rows(self):
        return [
            {"name": "signed.pdf", "status": "已簽署（未驗證）", "count": 1, "signers": "Alice"},
            {"name": "unsigned.pdf", "status": "未簽署", "count": 0, "signers": "—"},
            {"name": "broken.pdf", "status": "讀取異常", "count": 0, "signers": "—"},
        ]

    def test_filter_signed(self):
        rows = filter_rows(self._rows(), mode="已簽署")
        assert [r["name"] for r in rows] == ["signed.pdf"]

    def test_filter_unsigned(self):
        rows = filter_rows(self._rows(), mode="未簽署")
        assert [r["name"] for r in rows] == ["unsigned.pdf"]

    def test_filter_needs_check(self):
        rows = filter_rows(self._rows(), mode="需檢查")
        assert [r["name"] for r in rows] == ["broken.pdf"]

    def test_search_text(self):
        # 以簽署人 'Alice' 搜尋，僅命中 signed.pdf
        rows = filter_rows(self._rows(), search="Alice")
        assert [r["name"] for r in rows] == ["signed.pdf"]

    def test_search_no_match(self):
        rows = filter_rows(self._rows(), search="nonexistent")
        assert rows == []


class TestExportCsv:
    def test_export_creates_file(self, tmp_path):
        rows = [{"name": "a.pdf", "path": "/x/a.pdf", "status": "未簽署",
                 "signers": "—", "signed_at": "—", "count": 0,
                 "verification": "不適用", "modified": "2026-01-01", "size": 10}]
        out = tmp_path / "report.csv"
        export_csv(rows, str(out))
        assert out.is_file()
        with open(out, encoding="utf-8-sig") as f:
            content = f.read()
        assert "a.pdf" in content
        assert "未簽署" in content

    def test_formula_injection_escaped(self, tmp_path):
        rows = [{"name": "=CMD.pdf", "path": "/x/a.pdf", "status": "未簽署",
                 "signers": "—", "signed_at": "—", "count": 0,
                 "verification": "不適用", "modified": "2026-01-01", "size": 10}]
        out = tmp_path / "report.csv"
        export_csv(rows, str(out))
        with open(out, encoding="utf-8-sig") as f:
            content = f.read()
        assert "'=CMD.pdf" in content
