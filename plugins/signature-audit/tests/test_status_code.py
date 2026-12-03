"""SA-A2 簽章狀態圖示 API 測試。

驗證 status_code(path) 回傳四態狀態碼（unsigned/signed/problem/unverifiable），
供主程式工作區文件列表顯示對應圖示。使用 inspect_fn 注入 mock，不依賴真實 explorer。
"""
import threading
from pathlib import Path
import sys

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from service import status_code, STATUS_CODES


class FakeCancel:
    def __init__(self):
        self.report = None

    def is_set(self):
        return False


def _fake_inspect_factory():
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
        if path.name == "encrypted.pdf":
            return dict(base, status="已加密／無權限", verification="無法檢查")
        return base
    return fake_inspect


class TestStatusCode:
    def test_unsigned(self, tmp_path):
        (tmp_path / 'plain.pdf').write_bytes(b'%PDF-1.4')
        code = status_code(str(tmp_path / 'plain.pdf'),
                           inspect_fn=_fake_inspect_factory())
        assert code == "unsigned"

    def test_signed(self, tmp_path):
        (tmp_path / 'signed.pdf').write_bytes(b'%PDF-1.4')
        code = status_code(str(tmp_path / 'signed.pdf'),
                           inspect_fn=_fake_inspect_factory())
        assert code == "signed"

    def test_problem_on_read_error(self, tmp_path):
        (tmp_path / 'broken.pdf').write_bytes(b'%PDF-1.4')
        code = status_code(str(tmp_path / 'broken.pdf'),
                           inspect_fn=_fake_inspect_factory())
        assert code == "problem"

    def test_unverifiable_on_encrypted(self, tmp_path):
        (tmp_path / 'encrypted.pdf').write_bytes(b'%PDF-1.4')
        code = status_code(str(tmp_path / 'encrypted.pdf'),
                           inspect_fn=_fake_inspect_factory())
        assert code == "unverifiable"

    def test_missing_file_returns_problem(self, tmp_path):
        code = status_code(str(tmp_path / 'nope.pdf'),
                           inspect_fn=_fake_inspect_factory())
        assert code == "problem"

    def test_status_codes_constant_complete(self):
        assert set(STATUS_CODES) == {"unsigned", "signed", "problem", "unverifiable"}
        # 每個狀態碼有對應的圖示名稱與描述
        for key, (icon, desc) in STATUS_CODES.items():
            assert isinstance(icon, str) and icon
            assert isinstance(desc, str) and desc
