"""SM-A1 可視化有效性報告測試。

驗證 build_validity_report() 將既有盤點結果轉為逐簽章狀態卡資料，
且絕不偽造「已驗證」——未驗證項一律標註為「未驗證」。
"""
from pathlib import Path
import sys

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from service import build_validity_report, format_card


def _inspect_result(**overrides):
    base = {
        "path": r"C:\docs\contract.pdf",
        "name": "contract.pdf",
        "kind": ".pdf",
        "size": 12345,
        "modified": "2026-01-15 10:30",
        "status": "已簽署（未驗證）",
        "signers": "Alice、Bob",
        "signed_at": "2026-01-14 09:00",
        "count": 2,
        "verification": "未驗證（請用 Adobe／簽章查驗）",
        "details": [
            {"name": "Alice", "date": "2026-01-13 08:00"},
            {"name": "Bob", "date": "2026-01-14 09:00"},
        ],
        "source": "pyHanko",
    }
    base.update(overrides)
    return base


class TestBuildValidityReport:
    def test_signed_file_produces_cards(self):
        info = _inspect_result()
        report = build_validity_report(info, inspect_fn=None)
        assert report["file_name"] == "contract.pdf"
        assert report["file_path"] == r"C:\docs\contract.pdf"
        assert len(report["cards"]) == 2
        # 第一張卡：Alice
        c0 = report["cards"][0]
        assert c0["signer"] == "Alice"
        assert c0["signed_at"] == "2026-01-13 08:00"
        assert c0["integrity"] == "含簽章資料"
        assert c0["trust_chain"] == "未驗證"
        assert c0["revocation"] == "未檢查"
        assert c0["verified"] is False

    def test_never_claims_verified(self):
        """無論輸入如何，verified 絕不為 True（無信任鏈/撤銷判定）。"""
        # 即使 verification 文字寫「已驗證」，也必須降級為未驗證。
        info = _inspect_result(verification="已驗證", status="已簽署")
        report = build_validity_report(info, inspect_fn=None)
        for card in report["cards"]:
            assert card["verified"] is False
            assert "已驗證" not in card["trust_chain"].replace("未驗證", "")

    def test_unsigned_file_single_card(self):
        info = _inspect_result(
            status="未簽署", signers="—", signed_at="—", count=0,
            verification="不適用", details=[], source=None)
        report = build_validity_report(info, inspect_fn=None)
        assert len(report["cards"]) == 1
        card = report["cards"][0]
        assert card["signer"] == "—"
        assert card["integrity"] == "未簽署"
        assert card["verified"] is False

    def test_encrypted_file_flagged(self):
        info = _inspect_result(
            status="已加密／無權限", signers="—", signed_at="—", count=0,
            verification="無法檢查", details=[], source=None)
        report = build_validity_report(info, inspect_fn=None)
        assert report["flagged"] is True
        assert "加密" in report["note"]

    def test_read_error_flagged(self):
        info = _inspect_result(
            status="讀取異常", signers="—", signed_at="—", count=0,
            verification="無法檢查", details=[], source=None)
        report = build_validity_report(info, inspect_fn=None)
        assert report["flagged"] is True

    def test_missing_file_flagged(self):
        info = _inspect_result(status="不是檔案")
        report = build_validity_report(info, inspect_fn=None)
        assert report["flagged"] is True

    def test_multiple_signers_ordered(self):
        info = _inspect_result()
        report = build_validity_report(info, inspect_fn=None)
        names = [c["signer"] for c in report["cards"]]
        assert names == ["Alice", "Bob"]

    def test_no_details_falls_back_to_single_card(self):
        """有 count 但無 details 時，產生單張彙總卡而非空列表。"""
        info = _inspect_result(count=3, details=[])
        report = build_validity_report(info, inspect_fn=None)
        assert len(report["cards"]) == 1
        assert "3" in report["cards"][0]["signer"] or report["cards"][0]["signer"] != ""


class TestFormatCard:
    def test_render_contains_all_fields(self):
        card = {
            "signer": "Alice", "signed_at": "2026-01-13 08:00",
            "integrity": "含簽章資料", "trust_chain": "未驗證",
            "revocation": "未檢查", "verified": False,
        }
        text = format_card(card)
        assert "Alice" in text
        assert "2026-01-13 08:00" in text
        assert "含簽章資料" in text
        assert "未驗證" in text
        assert "未檢查" in text

    def test_unverified_marker_present(self):
        card = {
            "signer": "Bob", "signed_at": "—",
            "integrity": "含簽章資料", "trust_chain": "未驗證",
            "revocation": "未檢查", "verified": False,
        }
        text = format_card(card)
        assert "未驗證" in text
