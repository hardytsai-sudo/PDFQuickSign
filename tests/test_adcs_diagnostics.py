"""AD CS configuration and diagnostic UX regression tests (no Windows calls)."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import windows_ca


class CertificateDiagnosticsTests(unittest.TestCase):
    def _backend(self):
        b = windows_ca.WindowsCertificateBackend.__new__(windows_ca.WindowsCertificateBackend)
        b._exe = None
        b._selected_thumbprint = None
        return b

    def test_missing_template_does_not_request_or_generate_certificate(self):
        b = self._backend()
        with patch.dict(os.environ, {}, clear=True), patch.object(windows_ca.os, 'name', 'nt'):
            with patch.object(b, '_call', side_effect=AssertionError('Unexpected external call')):
                got = b.enroll_current_user()
        self.assertEqual('needs_template', got['status'])

    def test_existing_eligible_certificate_does_not_need_template(self):
        b = self._backend()
        with patch.object(b, '_call', return_value=(type('Proc', (), {'returncode':0, 'stdout':'CERT_READY\nCERT_UPN=alice@example.org\nTHUMBPRINT=ABC\n', 'stderr':''})(), {})):
            result = b.eligibility()
        self.assertEqual('ready', result['status'])

    def test_parse_rejected_certificate_reason(self):
        b = self._backend()
        result_text = ('CERT_BEGIN\nSUBJECT=CN=Test\nSTATUS=not_eligible\nREASON=Document Signing EKU required\nCERT_END\n'
                       'CERT_BEGIN\nSUBJECT=CN=Alice\nSTATUS=ready\nREASON=Eligible for document signing\nCERT_END\n')
        proc = type('Proc', (), {'returncode':0, 'stdout':result_text, 'stderr':''})()
        with patch.object(b, '_call', return_value=(proc, {})) as call:
            records = b.list_certificates()
        self.assertEqual('/diagnose', call.call_args.args[0][0])
        self.assertEqual(2, len(records))
        self.assertEqual('Document Signing EKU required', records[0]['reason'])
        self.assertEqual('ready', records[1]['status'])

    def test_summary_distinguishes_absence_and_ineligible(self):
        b = self._backend()
        with patch.object(b, 'list_certificates', return_value=[]):
            self.assertIn('沒有任何憑證', b.diagnostic_summary())
        with patch.object(b, 'list_certificates', return_value=[{'subject': 'CN=Test', 'reason': 'EKU required', 'status':'not_eligible'}]):
            self.assertIn('EKU required', b.diagnostic_summary())

    def test_native_signer_validity_guards_not_removed(self):
        cs = (ROOT / 'signing' / 'CertificateCms.cs').read_text(encoding='utf-8')
        for phrase in ['Certificate UPN is not current Windows user', 'Document Signing EKU required',
                       'Private key missing', 'X509RevocationMode.NoCheck', 'No matching personal Document Signing certificate']:
            self.assertIn(phrase, cs)
        self.assertIn('if (op == "/diagnose")', cs)


if __name__ == '__main__':
    unittest.main()
