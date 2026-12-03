"""DC-A5 簽章狀態比較測試。

驗證 compare_signatures()：
- 兩版簽章資訊（數量/簽署者/時間戳）正確呈現
- 差異清單（count/signers/signed_at）正確列出
- inspect_fn 注入 mock，不依賴真實簽章 PDF
- 僅讀取不驗證密碼學有效性（note 標註未驗證）
"""
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from service import compare_signatures, format_signature_compare


def _inspector(count=1, signers='Alice', signed_at='2026-01-01 10:00', status='已簽署（未驗證）'):
    def inspect(path):
        return {'path': str(path), 'name': Path(str(path)).name, 'count': count,
                'signers': signers, 'signed_at': signed_at, 'status': status,
                'details': [{'name': n} for n in signers.split('、') if n != '—']}
    return inspect


class TestCompareSignatures:
    def test_identical_signatures_no_diff(self):
        result = compare_signatures('a.pdf', 'b.pdf',
                                    inspect_fn=_inspector(count=2, signers='A、B'))
        assert result['left']['count'] == 2
        assert result['right']['count'] == 2
        assert result['differences'] == []

    def test_count_difference(self):
        left = _inspector(count=1)
        right = _inspector(count=3)
        # inspect_fn 需依路徑回傳不同結果
        def mixed(path):
            p = str(path)
            if 'a.pdf' in p:
                return left(p)
            return right(p)
        result = compare_signatures('a.pdf', 'b.pdf', inspect_fn=mixed)
        assert any('簽章數' in d for d in result['differences'])

    def test_signer_difference(self):
        def mixed(path):
            if 'a.pdf' in str(path):
                return _inspector(signers='Alice')('x')
            return _inspector(signers='Bob')('y')
        result = compare_signatures('a.pdf', 'b.pdf', inspect_fn=mixed)
        assert any('簽署者' in d for d in result['differences'])

    def test_timestamp_difference(self):
        def mixed(path):
            if 'a.pdf' in str(path):
                return _inspector(signed_at='2026-01-01 10:00')('x')
            return _inspector(signed_at='2026-02-02 11:00')('y')
        result = compare_signatures('a.pdf', 'b.pdf', inspect_fn=mixed)
        assert any('簽署時間' in d for d in result['differences'])

    def test_unsigned_both(self):
        def unsigned(path):
            return {'path': str(path), 'name': Path(str(path)).name, 'count': 0,
                    'signers': '—', 'signed_at': '—', 'status': '未簽署', 'details': []}
        result = compare_signatures('a.pdf', 'b.pdf', inspect_fn=unsigned)
        assert result['left']['count'] == 0
        assert result['right']['count'] == 0
        # 兩者皆未簽署：無差異（狀態相同）
        assert result['differences'] == []

    def test_note_disclaims_validation(self):
        result = compare_signatures('a.pdf', 'b.pdf', inspect_fn=_inspector())
        assert '未驗證' in result['note'] or '不驗證' in result['note']

    def test_left_right_names_present(self):
        result = compare_signatures('orig.pdf', 'new.pdf', inspect_fn=_inspector())
        assert result['left']['name'] == 'orig.pdf'
        assert result['right']['name'] == 'new.pdf'


class TestFormatSignatureReport:
    def test_renders_counts_and_diffs(self):
        result = compare_signatures('a.pdf', 'b.pdf', inspect_fn=_inspector(count=2))
        text = format_signature_compare(result)
        assert 'orig' in text or 'a.pdf' in text
        assert '2' in text

    def test_empty_diff_shows_same(self):
        result = compare_signatures('a.pdf', 'b.pdf', inspect_fn=_inspector())
        text = format_signature_compare(result)
        assert '相同' in text or '無差異' in text
