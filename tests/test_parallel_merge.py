"""Parallel branch merge tests use actual PDF /Sig RSA CMS (not mock bytes)."""
import datetime as dt
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

import pymupdf
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID

from signoff_v2 import create_signed_pdf, verify_evidence_pdf
from adobe_signature import seal_for_adobe, _verify_structure, count_adobe_signatures
from parallel_merge import (MANIFEST_NAME, merge_parallel, inspect_parallel,
                            export_parallel_report, is_parallel)


class Signer:
    def __init__(self, upn):
        self.upn = upn
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        now = dt.datetime.now(dt.timezone.utc)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, upn)])
        self.cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                     .public_key(self.key.public_key())
                     .serial_number(x509.random_serial_number())
                     .not_valid_before(now - dt.timedelta(days=1))
                     .not_valid_after(now + dt.timedelta(days=365))
                     .sign(self.key, hashes.SHA256()))
    def eligibility(self): return {'status': 'ready'}
    def sign(self, data):
        cms = (pkcs7.PKCS7SignatureBuilder().set_data(data)
               .add_signer(self.cert, self.key, hashes.SHA256())
               .sign(serialization.Encoding.DER,
                     [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary]))
        return {'cms': cms, 'certificate': {'upn': self.upn, 'thumbprint': 'test-thumb'}}
    def verify(self, payload, signature): return AnyVerifier().verify(payload, signature)


class AnyVerifier:
    def verify(self, payload, signature):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'payload'; s = Path(folder) / 'signature.cms'
            p.write_bytes(payload); s.write_bytes(signature)
            result = subprocess.run(['openssl', 'cms', '-verify', '-binary', '-noverify',
                                     '-inform', 'DER', '-in', str(s), '-content', str(p),
                                     '-out', str(Path(folder)/'verified')], capture_output=True)
        certs = pkcs7.load_der_pkcs7_certificates(signature)
        return {'valid': result.returncode == 0, 'upn': certs[0].subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value,
                'thumbprint': 'test-thumb', 'message': result.stderr.decode('utf-8',errors='replace')}


@pytest.fixture
def original(tmp_path):
    p = tmp_path / 'ISO-original.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((70, 70), 'ISO common original version 1')
        doc.save(p)
    return p


def make_branch(base, folder, who, use_ca=True, native=True):
    folder.mkdir(exist_ok=True)
    draft = folder / f'{who}-draft.pdf'
    with pymupdf.open(base) as doc:
        doc[0].insert_text((70, 105), f'Signed by {who}')
        doc.save(draft)
    upn = f'{who}@company.example'
    identity = {'source': 'windows_process_token', 'account': f'ORG\\{who}',
                'sid': f'S-1-5-21-111-222-333-{1000 + sum(map(ord, who))}', 'upn': upn}
    backend = Signer(upn) if use_ca else ADBackend()
    signed, _ = create_signed_pdf(str(draft), str(base), str(folder), identity,
                                  '審核同意', ca_backend=backend)
    if native:
        signed = seal_for_adobe(signed, str(folder), identity, '審核同意', ca_backend=backend)
    return Path(signed), backend, identity


class ADBackend:
    def eligibility(self): return {'status': 'no_certificate'}


def test_parallel_three_ca_branches_portfolio_and_final_seal(original, tmp_path):
    branches = [make_branch(original, tmp_path/f'signer-{n}', n) for n in ('A', 'B', 'C')]
    files = [x[0] for x in branches]
    product = Path(merge_parallel(files, tmp_path/'merged', ca_backend=AnyVerifier()))
    assert is_parallel(product)
    with pymupdf.open(original) as a, pymupdf.open(product) as b:
        assert b[0].get_pixmap().samples == a[0].get_pixmap().samples
        assert b[0].get_text() == a[0].get_text()
        for i, p in enumerate(files, 1):
            assert b.embfile_get(f'PDFQuickSign.branch.{i:03d}.pdf') == p.read_bytes()
        assert MANIFEST_NAME in b.embfile_names()
    checked = inspect_parallel(product, ca_backend=AnyVerifier())
    assert checked['valid'] and checked['branch_count'] == 3
    assert checked['all_branches_ca'] and not checked['container_ca_sealed']
    assert not checked['fully_ca_protected']
    reportfile = tmp_path / 'parallel_audit.json'
    assert export_parallel_report(product, reportfile, ca_backend=AnyVerifier())['valid']
    assert reportfile.is_file()
    for p in files:
        assert count_adobe_signatures(str(p)) == 1
        assert _verify_structure(p.read_bytes(), ca_backend=AnyVerifier())['count'] == 1
    # Approval by the collecting user: this ONE Adobe /Sig protects all branches.
    collector = Signer('collector@company.example')
    collector_identity = {'account': 'ORG\\collector', 'sid':'S-1-5-21-111-222-333-9999',
                          'upn': collector.upn}
    sealed = Path(seal_for_adobe(str(product), str(tmp_path), collector_identity,
                                 '平行會簽合併封存', ca_backend=collector))
    verified = inspect_parallel(sealed, ca_backend=AnyVerifier())
    assert verified['valid'] and verified['container_ca_sealed']
    assert verified['fully_ca_protected']
    assert count_adobe_signatures(str(sealed)) == 1
    assert _verify_structure(sealed.read_bytes(), ca_backend=AnyVerifier())['count'] == 1
    if shutil.which('pdfsig'):
        external = subprocess.run(['pdfsig', str(sealed)], capture_output=True, text=True)
        assert external.returncode == 0
        assert 'Signature is Valid' in external.stdout


def test_parallel_reject_different_originals(original, tmp_path):
    a, *_ = make_branch(original, tmp_path/'branch-a', 'A')
    other = tmp_path / 'changed-base.pdf'
    with pymupdf.open(original) as doc:
        doc[0].insert_text((70, 210), 'other source version')
        doc.save(other)
    b, *_ = make_branch(other, tmp_path/'branch-b', 'B')
    with pytest.raises(ValueError, match='共同原稿位元組不一致'):
        merge_parallel([a, b], tmp_path/'out', ca_backend=AnyVerifier())


def test_parallel_reject_duplicate_signer(original, tmp_path):
    a, *_ = make_branch(original, tmp_path/'branch-a', 'A')
    b, *_ = make_branch(original, tmp_path/'branch-b', 'A')
    with pytest.raises(ValueError, match='重複回傳'):
        merge_parallel([a, b], tmp_path/'out', ca_backend=AnyVerifier())


def test_parallel_reject_tampered_branch(original, tmp_path):
    a, *_ = make_branch(original, tmp_path/'branch-a', 'A')
    b, *_ = make_branch(original, tmp_path/'branch-b', 'B')
    damaged = tmp_path / 'tampered.pdf'
    contents = bytearray(b.read_bytes())
    contents[8] ^= 1  # one signed byte in %PDF header
    damaged.write_bytes(contents)
    with pytest.raises(ValueError, match='驗證|簽章'):
        merge_parallel([a, damaged], tmp_path/'out', ca_backend=AnyVerifier())


def test_parallel_detect_missing_or_changed_embedded_branch(original, tmp_path):
    a, *_ = make_branch(original, tmp_path/'branch-a', 'A')
    b, *_ = make_branch(original, tmp_path/'branch-b', 'B')
    product = Path(merge_parallel([a, b], tmp_path/'out', ca_backend=AnyVerifier()))
    with pymupdf.open(product) as doc:
        doc.embfile_del('PDFQuickSign.branch.002.pdf')
        altered = tmp_path / 'missing-branch.pdf'
        doc.save(altered)
    result = inspect_parallel(altered, ca_backend=AnyVerifier())
    assert not result['valid'] and result['errors']


def test_parallel_ad_only_not_promoted_to_ca(original, tmp_path):
    a, *_ = make_branch(original, tmp_path/'branch-a', 'A', use_ca=False, native=False)
    b, *_ = make_branch(original, tmp_path/'branch-b', 'B')
    product = Path(merge_parallel([a,b], tmp_path/'out', ca_backend=AnyVerifier()))
    report = inspect_parallel(product, ca_backend=AnyVerifier())
    assert report['valid'] and not report['all_branches_ca']
    assert report['branches'][0]['assurance'] == 'ad_session_only_not_cryptographic'
    assert not report['fully_ca_protected']


def test_parallel_unsupported_without_signoff_and_same_input(original, tmp_path):
    with pytest.raises(ValueError, match='2～'):
        merge_parallel([original], tmp_path/'out', ca_backend=AnyVerifier())
    with pytest.raises(ValueError, match='同一份檔案'):
        merge_parallel([original,original], tmp_path/'out', ca_backend=AnyVerifier())
    with pytest.raises(ValueError, match='缺少 PDFQuickSign'):
        merge_parallel([original, tmp_path/'other.pdf'], tmp_path/'out', ca_backend=AnyVerifier())


def test_gui_parallel_merge_and_export(original, tmp_path, monkeypatch):
    """Exercise the actual GUI command using signed PDFs and a no-CA collector."""
    import tkinter as tk
    from unittest.mock import patch
    from quick_sign import QuickSign
    import windows_ca
    from parallel_merge import is_parallel

    a, *_ = make_branch(original, tmp_path / 'branch-a', 'A')
    b, *_ = make_branch(original, tmp_path / 'branch-b', 'B')

    class VerifyOnly(AnyVerifier):
        def eligibility(self): return {'status': 'no_certificate'}

    monkeypatch.setattr(windows_ca, 'WindowsCertificateBackend', VerifyOnly)
    monkeypatch.setenv('APPDATA', str(tmp_path))
    root = tk.Tk()
    try:
        app = QuickSign(root, dnd_available=False)
        output_dir = tmp_path / 'gui-results'
        app.output_dir.set(str(output_dir))
        with patch('quick_sign.filedialog.askopenfilenames', return_value=(str(a), str(b))), \
             patch('quick_sign.messagebox.askyesno', return_value=True), \
             patch('quick_sign.messagebox.showinfo') as done, \
             patch('quick_sign.messagebox.showerror') as fail:
            app.merge_parallel_signoffs()
        assert not fail.called, fail.call_args
        assert done.called
        results = list(output_dir.glob('*.pdf'))
        assert len(results) == 1 and is_parallel(results[0])
        report_path = tmp_path / 'gui-audit.json'
        with patch('quick_sign.filedialog.askopenfilename', return_value=str(results[0])), \
             patch('quick_sign.filedialog.asksaveasfilename', return_value=str(report_path)), \
             patch('quick_sign.messagebox.askyesno', return_value=True), \
             patch('quick_sign.messagebox.showinfo') as saved, \
             patch('quick_sign.messagebox.showerror') as fail:
            app.inspect_audit_evidence()
        assert not fail.called, fail.call_args
        assert saved.called and report_path.is_file()
    finally:
        root.destroy()


def test_parallel_reject_body_text_modified_with_same_embedded_base(original, tmp_path):
    """Same base SHA alone is insufficient if one signer changed document text."""
    good, *_ = make_branch(original, tmp_path/'branch-a', 'A')
    folder = tmp_path/'branch-changed'; folder.mkdir()
    altered = folder/'altered-draft.pdf'
    with pymupdf.open(original) as doc:
        page = doc[0]
        page.add_redact_annot(pymupdf.Rect(69, 55, 280, 80), fill=(1, 1, 1))
        page.apply_redactions()
        page.insert_text((70, 70), 'Changed clauses document version 1')
        page.insert_text((70, 110), 'Signed by B')
        doc.save(altered)
    identity = {'source': 'windows_process_token', 'account': 'ORG\\B',
                'sid': 'S-1-5-21-111-222-333-1002', 'upn': 'B@company.example'}
    backend = Signer(identity['upn'])
    signed, _ = create_signed_pdf(str(altered), str(original), str(folder), identity,
                                  '同意', ca_backend=backend)
    signed = seal_for_adobe(signed, str(folder), identity, '同意', ca_backend=backend)
    assert verify_evidence_pdf(signed, ca_backend=AnyVerifier())['valid']
    with pytest.raises(ValueError, match='原稿正文文字遺失|修改|移位'):
        merge_parallel([good, signed], tmp_path/'out', ca_backend=AnyVerifier())


def test_parallel_reject_page_rotation_with_same_base(original, tmp_path):
    good, *_ = make_branch(original, tmp_path/'branch-a', 'A')
    folder = tmp_path/'branch-rotated'; folder.mkdir()
    rotated = folder/'rotated-draft.pdf'
    with pymupdf.open(original) as doc:
        doc[0].set_rotation(90)
        doc.save(rotated)
    identity = {'source': 'windows_process_token', 'account': 'ORG\\B',
                'sid': 'S-1-5-21-111-222-333-1002', 'upn': 'B@company.example'}
    backend = Signer(identity['upn'])
    signed, _ = create_signed_pdf(str(rotated), str(original), str(folder), identity,
                                  '同意', ca_backend=backend)
    with pytest.raises(ValueError, match='尺寸或旋轉'):
        merge_parallel([good, signed], tmp_path/'out', ca_backend=AnyVerifier())


def test_parallel_output_cannot_be_rasterized_as_unsigned_draft(original, tmp_path, monkeypatch):
    """Merged portfolio must not lose its attachments when using normal Save."""
    import tkinter as tk
    from quick_sign import QuickSign
    from PIL import Image
    from unittest.mock import patch

    a, *_ = make_branch(original, tmp_path/'branch-a', 'A')
    b, *_ = make_branch(original, tmp_path/'branch-b', 'B')
    merged = Path(merge_parallel([a,b], tmp_path/'out', ca_backend=AnyVerifier()))
    monkeypatch.setenv('APPDATA', str(tmp_path))
    root = tk.Tk()
    try:
        app = QuickSign(root, dnd_available=False)
        assert app.add_file(str(merged))
        app.output_dir.set(str(tmp_path/'dangerous-save'))
        app.files[str(merged)]['positions'][0] = [{'sx': .5, 'sy': .5, 'profile': '橫簽'}]
        result = app.save_one(str(merged))
        assert '平行會簽' in result
        with patch('quick_sign.messagebox.showwarning') as warning:
            app.confirm_document_signoff()
            assert warning.called
        assert inspect_parallel(merged, ca_backend=AnyVerifier())['valid']
    finally:
        root.destroy()
