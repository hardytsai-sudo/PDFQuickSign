# -*- coding: utf-8 -*-
"""SA-B1 自我簽章／不受信任憑證警示測試。

驗證 check_certificate_trust()：
- 自簽憑證（subject == issuer）→ WARN_SELF_SIGNED 警示
- CA 不在信任清單 → WARN_UNTRUSTED_CA 警示
- 可信 CA 在清單內且非自簽 → 無警示
- 有簽章但無憑證資料 → WARN_NO_CERT（保守標註，不誤報為無效）
- 回傳僅為警示列（list of dicts），絕不宣稱簽章無效、不自動加入信任清單

service 契約：
  check_certificate_trust(details, cert_reader=None, trusted_cas=None)
    -> list[{'index', 'name', 'code', 'label'}]
  format_trust_warnings(warnings) -> str（空清單回傳 ''）
"""
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from service import (
    check_certificate_trust,
    format_trust_warnings,
    WARN_SELF_SIGNED,
    WARN_UNTRUSTED_CA,
    WARN_NO_CERT,
    SA_B1_LABELS,
)


def _reader_from(field):
    """Mock cert reader：從欄位的 'cert' dict 讀取 subject/issuer。"""
    cert = field.get('cert') or {}
    subject = str(cert.get('subject', '')).strip()
    issuer = str(cert.get('issuer', '')).strip()
    return {'has_cert': bool(subject or issuer),
            'subject': subject, 'issuer': issuer}


class TestCheckCertificateTrust:
    def test_self_signed_warns(self):
        details = [{'name': 'A', 'cert': {'subject': 'Alice', 'issuer': 'Alice'}}]
        warnings = check_certificate_trust(details, cert_reader=_reader_from)
        assert len(warnings) == 1
        assert warnings[0]['code'] == WARN_SELF_SIGNED
        assert warnings[0]['index'] == 0
        assert warnings[0]['name'] == 'A'
        # 警示文案須含「未受信任」與「人工確認」，且不得宣稱無效
        assert '未受信任' in warnings[0]['label']
        assert '人工確認' in warnings[0]['label']

    def test_untrusted_ca_warns(self):
        details = [{'name': 'B', 'cert': {
            'subject': 'Bob Corp', 'issuer': 'Unknown Root CA'}}]
        warnings = check_certificate_trust(details, cert_reader=_reader_from,
                                           trusted_cas={'Trusted Root'})
        assert len(warnings) == 1
        assert warnings[0]['code'] == WARN_UNTRUSTED_CA

    def test_trusted_ca_no_warning(self):
        details = [{'name': 'C', 'cert': {
            'subject': 'Carol', 'issuer': 'Trusted Root'}}]
        warnings = check_certificate_trust(details, cert_reader=_reader_from,
                                           trusted_cas={'Trusted Root'})
        assert warnings == []

    def test_no_cert_data_warns_no_cert(self):
        details = [{'name': 'D'}, {'name': 'E', 'cert': None}]
        warnings = check_certificate_trust(details, cert_reader=_reader_from)
        assert len(warnings) == 2
        assert all(w['code'] == WARN_NO_CERT for w in warnings)
        # 保守標註：label 僅說「無法判斷」，不直接斷言簽章無效
        for w in warnings:
            assert '無法判斷' in w['label']

    def test_empty_details(self):
        assert check_certificate_trust([]) == []
        assert check_certificate_trust(None) == []

    def test_never_claims_invalidity(self):
        details = [{'name': 'X', 'cert': {'subject': 'S', 'issuer': 'S'}}]
        warnings = check_certificate_trust(details, cert_reader=_reader_from)
        for w in warnings:
            assert '無效' not in w['label']
            assert '撤銷' not in w['label']

    def test_mixed(self):
        details = [
            {'name': '1', 'cert': {'subject': 'A', 'issuer': 'A'}},
            {'name': '2', 'cert': {'subject': 'B', 'issuer': 'Trusted Root'}},
        ]
        warnings = check_certificate_trust(details, cert_reader=_reader_from,
                                           trusted_cas={'Trusted Root'})
        assert len(warnings) == 1
        assert warnings[0]['code'] == WARN_SELF_SIGNED
        assert warnings[0]['index'] == 0

    def test_trusted_match_case_insensitive(self):
        details = [{'name': 'C', 'cert': {
            'subject': 'Carol', 'issuer': 'trusted root'}}]
        warnings = check_certificate_trust(details, cert_reader=_reader_from,
                                           trusted_cas={'Trusted Root'})
        assert warnings == []

    def test_self_signed_not_double_flagged_as_untrusted(self):
        # 自簽憑證的 issuer 就是自己；不應同時產生 untrusted_ca 警示
        details = [{'name': 'A', 'cert': {'subject': 'Alice', 'issuer': 'Alice'}}]
        warnings = check_certificate_trust(details, cert_reader=_reader_from,
                                           trusted_cas={'Someone Else'})
        assert len(warnings) == 1
        assert warnings[0]['code'] == WARN_SELF_SIGNED

    def test_default_reader_cert_dict(self):
        # 不注入 reader：預設 _default_cert_reader 從 field['cert'] dict 讀取
        details = [{'name': 'A', 'cert': {'subject': 'Alice', 'issuer': 'Alice'}}]
        warnings = check_certificate_trust(details)
        assert len(warnings) == 1
        assert warnings[0]['code'] == WARN_SELF_SIGNED

    def test_default_reader_no_cert_key(self):
        details = [{'name': 'D'}]
        warnings = check_certificate_trust(details)
        assert len(warnings) == 1
        assert warnings[0]['code'] == WARN_NO_CERT


class TestFormatTrustWarnings:
    def test_empty(self):
        assert format_trust_warnings([]) == ''
        assert format_trust_warnings(None) == ''

    def test_with_warnings(self):
        warnings = [{'index': 0, 'name': 'A', 'code': WARN_SELF_SIGNED,
                     'label': SA_B1_LABELS[WARN_SELF_SIGNED]}]
        text = format_trust_warnings(warnings)
        assert '⚠' in text
        assert '自簽憑證' in text

    def test_multiple(self):
        warnings = [
            {'index': 0, 'name': 'A', 'code': WARN_SELF_SIGNED,
             'label': SA_B1_LABELS[WARN_SELF_SIGNED]},
            {'index': 1, 'name': 'B', 'code': WARN_UNTRUSTED_CA,
             'label': SA_B1_LABELS[WARN_UNTRUSTED_CA]},
        ]
        text = format_trust_warnings(warnings)
        assert '自簽憑證' in text and '發證 CA 不在信任清單' in text
        assert text.count('⚠') == 2
