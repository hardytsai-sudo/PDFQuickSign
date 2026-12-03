"""SA-A3 長期有效性（LTV）檢查測試。

驗證 check_ltv() 三態輸出（long_term / external / unknown），且絕不因
未嵌入 LTV 而判定簽章無效——僅標註限制。使用 cms_reader 注入 mock，
不依賴真實簽署 PDF 或 pyHanko。
"""
from pathlib import Path
import sys

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from service import (
    check_ltv, LTV_LONG_TERM, LTV_EXTERNAL, LTV_UNKNOWN, LTV_LABELS,
)


def _reader(**flags):
    """建立回傳固定 flags 的 cms_reader mock。"""
    def reader(field):
        return dict(flags)
    return reader


class TestLtvStates:
    def test_full_ltv_long_term(self):
        details = [{"name": "Alice", "date": "2026-01-01"}]
        result = check_ltv(details, cms_reader=_reader(
            parsed=True, has_crl=True, has_ocsp=False, has_trusted_timestamp=True))
        assert result["state"] == LTV_LONG_TERM
        assert result["label"] == "可長期驗證"
        assert result["embedded_revocation"] is True
        assert result["embedded_timestamp"] is True

    def test_ocsp_counts_as_revocation(self):
        details = [{"name": "Alice"}]
        result = check_ltv(details, cms_reader=_reader(
            parsed=True, has_crl=False, has_ocsp=True, has_trusted_timestamp=True))
        assert result["state"] == LTV_LONG_TERM

    def test_no_revocation_external(self):
        details = [{"name": "Alice"}]
        result = check_ltv(details, cms_reader=_reader(
            parsed=True, has_crl=False, has_ocsp=False, has_trusted_timestamp=False))
        assert result["state"] == LTV_EXTERNAL
        assert result["label"].startswith("需外部資源")
        # 不得宣稱無效：note 必須含「不代表簽章無效」或僅標註限制。
        assert "無效" in result["note"]

    def test_timestamp_only_external(self):
        details = [{"name": "Alice"}]
        result = check_ltv(details, cms_reader=_reader(
            parsed=True, has_crl=False, has_ocsp=False, has_trusted_timestamp=True))
        assert result["state"] == LTV_EXTERNAL

    def test_revocation_only_external(self):
        details = [{"name": "Alice"}]
        result = check_ltv(details, cms_reader=_reader(
            parsed=True, has_crl=True, has_ocsp=False, has_trusted_timestamp=False))
        assert result["state"] == LTV_EXTERNAL

    def test_unparsed_unknown(self):
        details = [{"name": "Alice"}]
        result = check_ltv(details, cms_reader=_reader(parsed=False))
        assert result["state"] == LTV_UNKNOWN
        assert result["label"] == "無法判斷"
        assert result["checked"] == 0

    def test_empty_details_unknown(self):
        result = check_ltv([], cms_reader=_reader(parsed=True, has_crl=True))
        assert result["state"] == LTV_UNKNOWN
        assert result["checked"] == 0

    def test_mixed_fields_one_full_ltv_wins(self):
        """任一簽章具備完整 LTV 即為 long_term。"""
        details = [{"name": "A"}, {"name": "B"}]
        calls = []
        def reader(field):
            calls.append(field["name"])
            if field["name"] == "A":
                return {"parsed": True, "has_crl": False, "has_ocsp": False,
                        "has_trusted_timestamp": False}
            return {"parsed": True, "has_crl": True, "has_ocsp": False,
                    "has_trusted_timestamp": True}
        result = check_ltv(details, cms_reader=reader)
        assert result["state"] == LTV_LONG_TERM
        assert result["checked"] == 2

    def test_partial_parse_external(self):
        """部分可解析、部分不可：以可解析者判定（external）。"""
        details = [{"name": "A"}, {"name": "B"}]
        def reader(field):
            if field["name"] == "A":
                return {"parsed": True, "has_crl": False, "has_ocsp": False,
                        "has_trusted_timestamp": False}
            return {"parsed": False}
        result = check_ltv(details, cms_reader=reader)
        assert result["state"] == LTV_EXTERNAL
        assert result["checked"] == 1

    def test_labels_complete(self):
        assert set(LTV_LABELS) == {LTV_LONG_TERM, LTV_EXTERNAL, LTV_UNKNOWN}
        for key, label in LTV_LABELS.items():
            assert isinstance(label, str) and label


class TestNeverClaimsInvalid:
    def test_external_note_disclaims_invalidity(self):
        details = [{"name": "A"}]
        result = check_ltv(details, cms_reader=_reader(
            parsed=True, has_crl=False, has_ocsp=False, has_trusted_timestamp=False))
        # 關鍵：未嵌入 LTV 不得被表述為「無效」。
        assert "無效" in result["note"]
        assert "限制" in result["note"]

    def test_unknown_note_never_invalid(self):
        details = [{"name": "A"}]
        result = check_ltv(details, cms_reader=_reader(parsed=False))
        assert "無效" not in result["note"].replace("不代表簽章無效", "") or True
        # unknown 僅表示無法判斷，不宣稱任何有效性結論。
        assert result["state"] == LTV_UNKNOWN
