"""Tests for BatchTools check_signature_status (BT-A5).

Verifies parameter validation, cancellation behavior, and correct reuse of
signature-audit's inspect_file logic without modifying source files.
"""
import sys
import threading
from pathlib import Path
from unittest.mock import patch, MagicMock

# Ensure the plugin package is importable in test context.
PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from service import check_signature_status


class FakeCancel:
    """Minimal cancel object compatible with host.run_background contract."""

    def __init__(self, pre_set=False):
        self._event = threading.Event()
        if pre_set:
            self._event.set()
        self.report = None  # optional progress callback

    def is_set(self):
        return self._event.is_set()

    def set(self):
        self._event.set()


def _make_pdf(tmp_path, name="sample.pdf", content=b"%PDF-1.4\n%%EOF"):
    p = tmp_path / name
    p.write_bytes(content)
    return p


class TestCheckSignatureStatus:
    def test_empty_paths_raises(self, tmp_path):
        cancel = FakeCancel()
        try:
            check_signature_status([], str(tmp_path), cancel)
            assert False, "Expected ValueError"
        except ValueError as exc:
            assert "1 至 100" in str(exc)

    def test_too_many_paths_raises(self, tmp_path):
        paths = [str(_make_pdf(tmp_path, f"f{i}.pdf")) for i in range(101)]
        cancel = FakeCancel()
        try:
            check_signature_status(paths, str(tmp_path), cancel)
            assert False, "Expected ValueError"
        except ValueError as exc:
            assert "1 至 100" in str(exc)

    def test_empty_output_dir_raises(self, tmp_path):
        pdf = _make_pdf(tmp_path)
        cancel = FakeCancel()
        try:
            check_signature_status([str(pdf)], "", cancel)
            assert False, "Expected ValueError"
        except ValueError as exc:
            assert "輸出資料夾" in str(exc)

    def test_invalid_output_dir_raises(self, tmp_path):
        pdf = _make_pdf(tmp_path)
        cancel = FakeCancel()
        bad_dir = tmp_path / "does_not_exist"
        try:
            check_signature_status([str(pdf)], str(bad_dir), cancel)
            assert False, "Expected ValueError"
        except ValueError as exc:
            assert "有效的輸出資料夾" in str(exc)

    def test_cancel_before_start_returns_empty(self, tmp_path):
        pdf = _make_pdf(tmp_path)
        cancel = FakeCancel(pre_set=True)
        # 取消已設定時應直接回傳空列表，不載入 explorer、不處理任何檔案。
        records = check_signature_status([str(pdf)], str(tmp_path), cancel)
        assert records == []

    def test_single_unsigned_pdf_returns_summary(self, tmp_path):
        pdf = _make_pdf(tmp_path, "unsigned.pdf")
        cancel = FakeCancel()
        with patch("service.explorer", create=True) as mock_explorer:
            mock_explorer.inspect_file.return_value = {
                "status": "未簽署", "signers": "—", "signed_at": "—",
                "count": 0, "verification": "不適用"
            }
            records = check_signature_status([str(pdf)], str(tmp_path), cancel)
        assert len(records) == 1
        name, summary = records[0]
        assert name == "unsigned.pdf"
        assert "未簽章" in summary

    def test_signed_pdf_returns_count(self, tmp_path):
        pdf = _make_pdf(tmp_path, "signed.pdf")
        cancel = FakeCancel()
        with patch("service.explorer", create=True) as mock_explorer:
            mock_explorer.inspect_file.return_value = {
                "status": "已簽署（未驗證）", "signers": "Alice", "signed_at": "2026-01-01 10:00",
                "count": 1, "verification": "未驗證"
            }
            records = check_signature_status([str(pdf)], str(tmp_path), cancel)
        assert len(records) == 1
        name, summary = records[0]
        assert name == "signed.pdf"
        assert "已簽章 (1 個)" in summary

    def test_inspect_file_exception_recorded(self, tmp_path):
        pdf = _make_pdf(tmp_path, "broken.pdf")
        cancel = FakeCancel()
        with patch("service.explorer", create=True) as mock_explorer:
            mock_explorer.inspect_file.side_effect = RuntimeError("PDF 損毀")
            records = check_signature_status([str(pdf)], str(tmp_path), cancel)
        assert len(records) == 1
        name, summary = records[0]
        assert name == "broken.pdf"
        assert "檢查失敗" in summary

    def test_progress_report_called(self, tmp_path):
        pdf = _make_pdf(tmp_path, "prog.pdf")
        cancel = FakeCancel()
        reported = []
        cancel.report = lambda v: reported.append(v)
        with patch("service.explorer", create=True) as mock_explorer:
            mock_explorer.inspect_file.return_value = {
                "status": "未簽署", "signers": "—", "signed_at": "—",
                "count": 0, "verification": "不適用"
            }
            check_signature_status([str(pdf)], str(tmp_path), cancel)
        assert len(reported) == 1
        assert reported[0]["index"] == 1
        assert reported[0]["total"] == 1
        assert reported[0]["name"] == "prog.pdf"

    def test_multiple_files_all_processed(self, tmp_path):
        pdfs = [_make_pdf(tmp_path, f"doc{i}.pdf") for i in range(3)]
        cancel = FakeCancel()
        with patch("service.explorer", create=True) as mock_explorer:
            mock_explorer.inspect_file.return_value = {
                "status": "未簽署", "signers": "—", "signed_at": "—",
                "count": 0, "verification": "不適用"
            }
            records = check_signature_status([str(p) for p in pdfs], str(tmp_path), cancel)
        assert len(records) == 3
        for i, (name, _) in enumerate(records):
            assert name == f"doc{i}.pdf"

    def test_source_files_not_modified(self, tmp_path):
        pdf = _make_pdf(tmp_path, "immutable.pdf", content=b"%PDF-1.4\noriginal")
        before = pdf.read_bytes()
        cancel = FakeCancel()
        with patch("service.explorer", create=True) as mock_explorer:
            mock_explorer.inspect_file.return_value = {
                "status": "未簽署", "signers": "—", "signed_at": "—",
                "count": 0, "verification": "不適用"
            }
            check_signature_status([str(pdf)], str(tmp_path), cancel)
        assert pdf.read_bytes() == before
