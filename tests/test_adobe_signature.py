"""Native PDF /Sig tests use a real RSA certificate and detached CMS, not mock bytes."""
import datetime as dt
from pathlib import Path
import shutil
import subprocess

import pytest
import pymupdf
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID
from pypdf import PdfReader

from adobe_signature import seal_for_adobe, _verify_structure, inspect_adobe_signature, count_adobe_signatures
from signoff_v2 import create_signed_pdf, verify_evidence_pdf, EMBEDDED_NAME

IDENTITY = {'account': 'ORG\\test', 'sid': 'S-1-5-21-111-222-333-1000',
            'upn': 'test@company.example', 'source': 'windows_process_token'}


class ADBackend:
    def eligibility(self): return {'status': 'no_certificate'}


class LocalTestCertificate:
    def __init__(self, upn=IDENTITY['upn']):
        self.upn = upn
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        n = dt.datetime.now(dt.timezone.utc)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'TEST PDF Signer')])
        self.cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                     .public_key(self.key.public_key()).serial_number(x509.random_serial_number())
                     .not_valid_before(n-dt.timedelta(days=1)).not_valid_after(n+dt.timedelta(days=365))
                     .sign(self.key, hashes.SHA256()))
    def eligibility(self): return {'status': 'ready'}
    def sign(self, data):
        cms = (pkcs7.PKCS7SignatureBuilder().set_data(data).add_signer(self.cert, self.key, hashes.SHA256())
               .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature,
                                                  pkcs7.PKCS7Options.Binary]))
        return {'cms': cms, 'certificate': {'upn': self.upn, 'thumbprint': 'localtest'}}
    def verify(self, payload, signature):
        if not shutil.which('openssl'):
            raise RuntimeError('OpenSSL needed for cryptographic test verification')
        import tempfile
        with tempfile.TemporaryDirectory() as path:
            src, sig = Path(path)/'data', Path(path)/'sig'
            src.write_bytes(payload); sig.write_bytes(signature)
            command = subprocess.run(['openssl', 'cms', '-verify', '-binary', '-noverify',
                                      '-inform', 'DER', '-in', str(sig), '-content', str(src),
                                      '-out', str(Path(path)/'out')], capture_output=True)
            return {'valid': command.returncode == 0, 'message': command.stderr.decode('utf-8',errors='replace')}


def _first_evidence(tmp_path):
    original = tmp_path / 'original.pdf'
    draft = tmp_path / 'draft.pdf'
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((70,70),'ISO test baseline')
        pdf.save(original)
    with pymupdf.open(original) as pdf:
        pdf[0].insert_text((70,110),'Signed by A')
        pdf.save(draft)
    confirmed, _ = create_signed_pdf(str(draft), str(original), str(tmp_path),
                                     IDENTITY, '已審閱', ca_backend=ADBackend())
    return Path(confirmed)


def test_acrobat_approval_field_and_bytesigned_integrity(tmp_path):
    first = _first_evidence(tmp_path)
    cert = LocalTestCertificate()
    final = Path(seal_for_adobe(str(first), str(tmp_path), IDENTITY, '核准', ca_backend=cert))
    assert final.read_bytes().startswith(first.read_bytes()), 'must preserve original revision'
    info = _verify_structure(final.read_bytes(), ca_backend=cert)
    assert info['byte_range'][0] == 0
    assert PdfReader(final).get_fields()
    assert str(list(PdfReader(final).get_fields().values())[-1]['/FT']) == '/Sig'
    report = verify_evidence_pdf(str(final), ca_backend=ADBackend())
    assert report['valid'] and report['events'][0]['method'] == 'windows_ad_session'
    with pymupdf.open(str(first)) as a, pymupdf.open(str(final)) as b:
        assert a[0].get_pixmap().samples == b[0].get_pixmap().samples
        assert b.embfile_get(EMBEDDED_NAME) == a.embfile_get(EMBEDDED_NAME)


def test_modify_after_signature_detected_by_cms(tmp_path):
    first = _first_evidence(tmp_path)
    cert = LocalTestCertificate()
    final = Path(seal_for_adobe(str(first), str(tmp_path), IDENTITY, '核准', ca_backend=cert))
    damaged = bytearray(final.read_bytes())
    pos = damaged.find(b'%PDF-')
    assert pos >= 0
    damaged[pos + 5:pos + 8] = b'1.6'  # harmless header change, but signed bytes differ
    with pytest.raises(ValueError,match='憑證簽章未通過'): _verify_structure(bytes(damaged), ca_backend=cert)


def test_ad_fallback_cannot_claim_adobe_signature(tmp_path):
    first = _first_evidence(tmp_path)
    with pytest.raises(RuntimeError,match='需要個人憑證'):
        seal_for_adobe(str(first), str(tmp_path), IDENTITY,'核准',ca_backend=ADBackend())


def test_three_independent_ca_signers_preserve_each_prior_pdf_revision(tmp_path):
    first = _first_evidence(tmp_path)
    certs = [LocalTestCertificate(f'signer{i}@company.example') for i in range(1, 4)]
    revisions = [first]
    for i, cert in enumerate(certs, 1):
        identity = {**IDENTITY, 'account': f'ORG\\signer{i}', 'upn': cert.upn}
        out = Path(seal_for_adobe(str(revisions[-1]), str(tmp_path), identity,
                                  f'第{i}位核准', ca_backend=cert))
        assert out.read_bytes().startswith(revisions[-1].read_bytes())
        assert count_adobe_signatures(str(out)) == i
        assert _verify_structure(out.read_bytes(), ca_backend=cert)['count'] == i
        revisions.append(out)
    signed = revisions[-1]
    names = [x['name'] for x in _verify_structure(signed.read_bytes())['signatures']]
    assert names == [f'ORG\\signer{i}' for i in range(1, 4)]
    assert verify_evidence_pdf(str(signed), ca_backend=ADBackend())['valid']
    with pymupdf.open(first) as original, pymupdf.open(signed) as done:
        assert original[0].get_pixmap().samples == done[0].get_pixmap().samples
        assert original.embfile_get(EMBEDDED_NAME) == done.embfile_get(EMBEDDED_NAME)
    if shutil.which('pdfsig'):
        result = subprocess.run(['pdfsig', str(signed)], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert result.stdout.count('Signature Type: adbe.pkcs7.detached') == 3, result.stdout
        assert result.stdout.count('Signature Validation: Signature is Valid') == 3, result.stdout


def test_tampered_first_revision_prevents_third_signer(tmp_path):
    first = _first_evidence(tmp_path)
    cert = LocalTestCertificate()
    signed1 = Path(seal_for_adobe(str(first), str(tmp_path), IDENTITY, '簽署1', ca_backend=cert))
    signed2 = Path(seal_for_adobe(str(signed1), str(tmp_path), IDENTITY, '簽署2', ca_backend=cert))
    tampered = tmp_path / 'tampered.pdf'
    content = bytearray(signed2.read_bytes())
    content[5:8] = b'1.6'
    tampered.write_bytes(content)
    with pytest.raises(ValueError, match='第 1 筆.*未通過驗證'):
        seal_for_adobe(str(tampered), str(tmp_path), IDENTITY, '簽署3', ca_backend=cert)


def test_unsigned_append_after_last_signature_is_rejected(tmp_path):
    first = _first_evidence(tmp_path)
    cert = LocalTestCertificate()
    signed = Path(seal_for_adobe(str(first), str(tmp_path), IDENTITY, '簽署1', ca_backend=cert))
    changed = tmp_path / 'appended.pdf'
    changed.write_bytes(signed.read_bytes() + b'\n%unsanctioned modification\n')
    with pytest.raises(ValueError, match='未經簽署'):
        seal_for_adobe(str(changed), str(tmp_path), IDENTITY, '簽署2', ca_backend=cert)


def test_modified_evidence_refuses_sealing(tmp_path):
    first = _first_evidence(tmp_path)
    changed = tmp_path / 'changed.pdf'
    with pymupdf.open(first) as pdf:
        pdf[0].insert_text((70,140),'UNAUTHORIZED CHANGE')
        pdf.save(changed)
    with pytest.raises(ValueError,match='稽核證據驗證不通過'):
        seal_for_adobe(str(changed), str(tmp_path), IDENTITY,'核准',ca_backend=LocalTestCertificate())


def test_independent_poppler_pdfsig_can_read_native_signature(tmp_path):
    if not shutil.which('pdfsig'):
        pytest.skip('pdfsig not available on this machine')
    first = _first_evidence(tmp_path)
    cert = LocalTestCertificate()
    final = seal_for_adobe(str(first), str(tmp_path), IDENTITY, '核准', ca_backend=cert)
    result = subprocess.run(['pdfsig', str(final)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert 'Signature Type: adbe.pkcs7.detached' in result.stdout
    assert 'Signature Validation: Signature is Valid' in result.stdout
    assert 'Total document signed' in result.stdout
