# -*- coding: utf-8 -*-
"""SM-B1 保留政策／歸檔標記測試。

驗證 mark_retention / unmark_retention / list_retention / export_retention_csv /
format_retention_row：
- 標記持久化（JSON 寫入與讀回）
- 狀態驗證（未知狀態拋錯）
- 清單篩選（state / search）
- CSV 匯出（O_EXCL 不覆寫、utf-8-sig BOM）
- 純記錄不改動 PDF
"""
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from service import (
    RETAIN_ACTIVE,
    RETAIN_ARCHIVE_READY,
    RETAIN_ARCHIVED,
    RETENTION_LABELS,
    mark_retention,
    unmark_retention,
    list_retention,
    export_retention_csv,
    format_retention_row,
)


class TestMarkRetention:
    def test_mark_and_read_back(self, tmp_path):
        rf = str(tmp_path / "records.json")
        result = mark_retention("C:\\docs\\contract.pdf", RETAIN_ACTIVE, note="保留 3 年", record_file=rf)
        assert result["path"] == "C:\\docs\\contract.pdf"
        assert result["state"] == RETAIN_ACTIVE
        assert result["note"] == "保留 3 年"
        assert result["updated_at"]

        # JSON 持久化驗證
        import json
        data = json.loads(Path(rf).read_text(encoding="utf-8"))
        assert "C:\\docs\\contract.pdf" in data
        assert data["C:\\docs\\contract.pdf"]["state"] == RETAIN_ACTIVE

    def test_all_three_states(self, tmp_path):
        rf = str(tmp_path / "records.json")
        for state in (RETAIN_ACTIVE, RETAIN_ARCHIVE_READY, RETAIN_ARCHIVED):
            result = mark_retention(f"/tmp/{state}.pdf", state, record_file=rf)
            assert result["state"] == state

    def test_unknown_state_raises(self, tmp_path):
        rf = str(tmp_path / "records.json")
        try:
            mark_retention("/tmp/x.pdf", "invalid_state", record_file=rf)
            assert False, "應拋 ValueError"
        except ValueError:
            pass

    def test_empty_path_raises(self, tmp_path):
        rf = str(tmp_path / "records.json")
        try:
            mark_retention("", RETAIN_ACTIVE, record_file=rf)
            assert False, "應拋 ValueError"
        except ValueError:
            pass

    def test_note_truncated_to_500(self, tmp_path):
        rf = str(tmp_path / "records.json")
        result = mark_retention("/tmp/x.pdf", RETAIN_ACTIVE, note="x" * 600, record_file=rf)
        assert len(result["note"]) == 500

    def test_overwrite_existing_mark(self, tmp_path):
        rf = str(tmp_path / "records.json")
        mark_retention("/tmp/x.pdf", RETAIN_ACTIVE, note="old", record_file=rf)
        result = mark_retention("/tmp/x.pdf", RETAIN_ARCHIVED, note="new", record_file=rf)
        assert result["state"] == RETAIN_ARCHIVED
        assert result["note"] == "new"

    def test_does_not_modify_pdf(self, tmp_path):
        pdf = tmp_path / "doc.pdf"
        pdf.write_bytes(b"%PDF-1.4 fake")
        before = pdf.read_bytes()
        rf = str(tmp_path / "records.json")
        mark_retention(str(pdf), RETAIN_ACTIVE, record_file=rf)
        assert pdf.read_bytes() == before


class TestUnmarkRetention:
    def test_remove_existing(self, tmp_path):
        rf = str(tmp_path / "records.json")
        mark_retention("/tmp/x.pdf", RETAIN_ACTIVE, record_file=rf)
        assert unmark_retention("/tmp/x.pdf", record_file=rf) is True
        assert list_retention(record_file=rf) == []

    def test_remove_nonexistent(self, tmp_path):
        rf = str(tmp_path / "records.json")
        assert unmark_retention("/tmp/never.pdf", record_file=rf) is False

    def test_empty_path_raises(self, tmp_path):
        rf = str(tmp_path / "records.json")
        try:
            unmark_retention("", record_file=rf)
            assert False, "應拋 ValueError"
        except ValueError:
            pass


class TestListRetention:
    def _seed(self, rf):
        mark_retention("/docs/contract_a.pdf", RETAIN_ACTIVE, note="合約 A", record_file=rf)
        mark_retention("/docs/invoice_b.pdf", RETAIN_ARCHIVE_READY, note="發票 B", record_file=rf)
        mark_retention("/docs/old_c.pdf", RETAIN_ARCHIVED, note="舊檔 C", record_file=rf)

    def test_list_all(self, tmp_path):
        rf = str(tmp_path / "records.json")
        self._seed(rf)
        rows = list_retention(record_file=rf)
        assert len(rows) == 3
        labels = {r["label"] for r in rows}
        assert labels == {"保留中", "可歸檔", "已歸檔"}

    def test_filter_by_state(self, tmp_path):
        rf = str(tmp_path / "records.json")
        self._seed(rf)
        rows = list_retention(state=RETAIN_ARCHIVED, record_file=rf)
        assert len(rows) == 1
        assert rows[0]["path"] == "/docs/old_c.pdf"

    def test_filter_by_search(self, tmp_path):
        rf = str(tmp_path / "records.json")
        self._seed(rf)
        rows = list_retention(search="合約", record_file=rf)
        assert len(rows) == 1
        assert rows[0]["path"] == "/docs/contract_a.pdf"

    def test_search_case_insensitive(self, tmp_path):
        rf = str(tmp_path / "records.json")
        self._seed(rf)
        rows = list_retention(search="INVOICE", record_file=rf)
        assert len(rows) == 1

    def test_empty_records(self, tmp_path):
        rf = str(tmp_path / "records.json")
        assert list_retention(record_file=rf) == []

    def test_sorted_by_updated_desc(self, tmp_path):
        rf = str(tmp_path / "records.json")
        mark_retention("/a.pdf", RETAIN_ACTIVE, record_file=rf)
        import time; time.sleep(0.01)
        mark_retention("/b.pdf", RETAIN_ACTIVE, record_file=rf)
        rows = list_retention(record_file=rf)
        assert rows[0]["path"] == "/b.pdf"


class TestExportRetentionCsv:
    def _rows(self):
        return [
            {"path": "/a.pdf", "label": "保留中", "note": "備註 A", "updated_at": "2026-11-30 10:00:00"},
            {"path": "/b.pdf", "label": "已歸檔", "note": "", "updated_at": "2026-11-30 11:00:00"},
        ]

    def test_export_creates_csv(self, tmp_path):
        out = str(tmp_path / "export.csv")
        result = export_retention_csv(self._rows(), out)
        assert Path(result).is_file()
        content = Path(result).read_text(encoding="utf-8-sig")
        assert "檔案路徑" in content
        assert "/a.pdf" in content
        assert "保留中" in content

    def test_existing_file_raises(self, tmp_path):
        out = str(tmp_path / "export.csv")
        export_retention_csv(self._rows(), out)
        try:
            export_retention_csv(self._rows(), out)
            assert False, "應拋 FileExistsError"
        except FileExistsError:
            pass

    def test_empty_path_raises(self, tmp_path):
        try:
            export_retention_csv(self._rows(), "")
            assert False, "應拋 ValueError"
        except ValueError:
            pass

    def test_empty_rows_writes_header_only(self, tmp_path):
        out = str(tmp_path / "empty.csv")
        export_retention_csv([], out)
        content = Path(out).read_text(encoding="utf-8-sig")
        assert "檔案路徑" in content
        assert "/a.pdf" not in content


class TestFormatRetentionRow:
    def test_with_note(self):
        row = {"label": "保留中", "path": "/a.pdf", "note": "備註", "updated_at": "2026-11-30 10:00:00"}
        text = format_retention_row(row)
        assert "保留中" in text
        assert "/a.pdf" in text
        assert "備註" in text

    def test_without_note(self):
        row = {"label": "已歸檔", "path": "/b.pdf", "note": "", "updated_at": "2026-11-30 11:00:00"}
        text = format_retention_row(row)
        assert "已歸檔" in text
        assert "/b.pdf" in text
        # no note section between path and updated_at
        after_path = text.split("/b.pdf")[1]
        assert "2026-11-30 11:00:00" in after_path

    def test_empty_row(self):
        assert format_retention_row({}) == ""
