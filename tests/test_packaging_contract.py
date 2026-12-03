"""Cross-platform source/package tests; not Windows certificate or antivirus E2E."""
import ast
import json
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

class PackageTests(unittest.TestCase):
    def test_all_python_parses(self):
        for file in ROOT.glob('*.py'):
            with self.subTest(file=file.name):
                ast.parse(file.read_text(encoding='utf-8'), filename=str(file))

    def test_sources_present(self):
        for name in ['launcher.py', 'quick_sign.py', 'windows_ca.py', 'windows_cng_signer.py',
                     'signing/CertificateCms.cs', 'outlook_addin/Connect.cs', 'outlook_addin/Probe.cs',
                     'Build_CxFreeze.ps1', 'setup_cxfreeze.py',
                     'Build_Installer.ps1', 'installer/PDFQuickSign.iss',
                     'requirements.txt']:
            with self.subTest(file=name):
                self.assertTrue((ROOT / name).is_file())

    def test_signing_helper_requires_precompiled_binary(self):
        import windows_ca
        b = windows_ca.WindowsCertificateBackend.__new__(windows_ca.WindowsCertificateBackend)
        b._exe = None
        b._selected_thumbprint = None
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(sys, '_MEIPASS', tmp, create=True):
                with self.assertRaisesRegex(RuntimeError, '預先編譯'):
                    b._helper()
                out = Path(tmp) / 'signing' / 'PDFQuickSign.CertificateCms.exe'
                out.parent.mkdir()
                out.write_bytes(b'compiled-helper-placeholder')
                self.assertEqual(b._helper(), out)

    def test_no_runtime_compiler_in_cert_backend(self):
        text = (ROOT / 'windows_ca.py').read_text(encoding='utf-8')
        self.assertNotIn('PDFQUICKSIGN_DEV_COMPILE_CMS', text)
        self.assertNotIn('csc.exe', text)

    def test_build_mode_is_cxfreeze_multifile(self):
        script = (ROOT / 'Build_CxFreeze.ps1').read_text(encoding='utf-8')
        setup = (ROOT / 'setup_cxfreeze.py').read_text(encoding='utf-8')
        self.assertIn("@('main', 'signing', 'outlook')", script)
        self.assertIn("'--self-test'", script)
        self.assertIn('build_exe', script)
        self.assertIn('Release_cxfreeze', setup)
        self.assertNotIn('onefile', setup.lower())
        self.assertNotIn('PyInstaller.__main__', setup)
        signing_block = setup.split('if ROLE == "main" and FLAVOR == "signing-only":', 1)[1]
        self.assertNotIn('"outlook_integration"', signing_block.split('if ROLE == "signing":', 1)[0])
        self.assertIn('(ROOT / "outlook_addin", "outlook_addin")', setup)
        self.assertIn('(ROOT / "assets" / "icons_transparent", "assets/icons_transparent")', setup)

    def test_signing_package_keeps_builtin_outlook_integration(self):
        profile = json.loads((ROOT / 'package-profile-signing.json').read_text(encoding='utf-8'))
        self.assertIn('outlook', profile['features'])

    def test_quick_sign_uses_native_cms(self):
        text = (ROOT / 'quick_sign.py').read_text(encoding='utf-8')
        self.assertIn('sign_pdf_with_windows_certificate', text)
        self.assertIn('WindowsCertificateBackend', text)

    def test_native_helper_has_all_protocol_commands(self):
        s = (ROOT / 'signing' / 'CertificateCms.cs').read_text(encoding='utf-8')
        for name in ['/list', '/find', '/info', '/rawsign', '/sign', '/verify']:
            self.assertIn(name, s)
        self.assertIn('StoreLocation.CurrentUser', s)
        self.assertIn('X509RevocationMode.NoCheck', s)
        self.assertNotIn('Export(', s)

if __name__ == '__main__':
    unittest.main()
