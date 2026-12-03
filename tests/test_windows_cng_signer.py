"""pyHanko bridge tests; production private keys stay in Windows CNG/CAPI."""
import datetime as dt

import pymupdf
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from asn1crypto import x509 as asn1_x509
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko_certvalidator import ValidationContext


class _TestWindowsProvider:
    """Test double for CNG only; it exposes public DER, never private bytes."""
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'PDFQuickSign test signer')])
        self.cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                     .public_key(self.key.public_key()).serial_number(x509.random_serial_number())
                     .not_valid_before(dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1))
                     .not_valid_after(dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2))
                     .sign(self.key, hashes.SHA256()))

    def certificate_material(self):
        return {'certificate_der': self.cert.public_bytes(serialization.Encoding.DER),
                'chain_der': [], 'algorithm': 'RSA',
                'certificate': {'upn': 'signer@example.test', 'thumbprint': 'test',
                                'subject': self.cert.subject.rfc4514_string(),
                                'issuer': self.cert.issuer.rfc4514_string()}}

    def sign_prehash_attributes(self, data):
        return self.key.sign(data, padding.PKCS1v15(), hashes.SHA256())


def test_pyhanko_cng_bridge_emits_cryptographically_valid_pdf_signature(tmp_path, monkeypatch):
    import windows_ca
    from windows_cng_signer import sign_pdf_with_windows_certificate

    backend = _TestWindowsProvider()
    monkeypatch.setattr(windows_ca, 'WindowsCertificateBackend', lambda: backend)
    source, signed = tmp_path / 'input.pdf', tmp_path / 'signed.pdf'
    with pymupdf.open() as document:
        document.new_page().insert_text((72, 72), 'PDFQuickSign pyHanko test')
        document.save(source)
    result = sign_pdf_with_windows_certificate(
        str(source), str(signed), {'upn': 'signer@example.test', 'account': 'TEST\\signer'},
        'Test approval'
    )
    assert result['engine'] == 'pyHanko + Windows CNG/CryptoAPI'
    with signed.open('rb') as handle:
        embedded = PdfFileReader(handle).embedded_signatures[0]
        status = validate_pdf_signature(
            embedded,
            signer_validation_context=ValidationContext(trust_roots=[
                asn1_x509.Certificate.load(backend.cert.public_bytes(serialization.Encoding.DER))
            ]),
        )
    assert status.intact and status.valid


def test_pyhanko_cng_bridge_refuses_certificate_identity_mismatch(tmp_path, monkeypatch):
    import windows_ca
    from windows_cng_signer import sign_pdf_with_windows_certificate

    backend = _TestWindowsProvider()
    monkeypatch.setattr(windows_ca, 'WindowsCertificateBackend', lambda: backend)
    source = tmp_path / 'input.pdf'
    with pymupdf.open() as document:
        document.new_page()
        document.save(source)
    try:
        sign_pdf_with_windows_certificate(str(source), str(tmp_path / 'signed.pdf'),
                                          {'upn': 'other@example.test', 'account': 'TEST\\other'}, 'Test')
    except RuntimeError as exc:
        assert '身分不符' in str(exc)
    else:
        raise AssertionError('certificate identity mismatch must fail closed')
