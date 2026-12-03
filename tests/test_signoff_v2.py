"""Integration tests for multi-signature evidence, no Windows identity faking in production."""
import base64
import copy
import json
from pathlib import Path
import subprocess

import pytest
import pymupdf

from signoff_v2 import (create_signed_pdf, verify_evidence_pdf, EMBEDDED_NAME,
                        ORIGINAL_NAME, digest)
from audit_evidence import _canonical_json


class TestADBackend:
    def eligibility(self):
        return {'status': 'no_certificate', 'message': 'test workstation lacks cert'}
    def verify(self, payload, cms):
        return {'valid': False}


class _CABackend:
    """Test-only cryptographic backend; not the shipped Windows CMS signer."""
    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric import ed25519
        self.key = ed25519.Ed25519PrivateKey.generate()
    def eligibility(self):
        return {'status': 'ready'}
    def sign(self, payload):
        return {'cms': self.key.sign(payload), 'certificate': {
            'thumbprint': 'TEST123', 'upn': 'test@company.example'}}
    def verify(self, payload, cms):
        try:
            self.key.public_key().verify(cms, payload)
            return {'valid': True, 'thumbprint': 'TEST123', 'upn': 'test@company.example'}
        except Exception:
            return {'valid': False, 'thumbprint': 'TEST123', 'upn': 'test@company.example'}


class TestBadCertBackend:
    def eligibility(self):
        return {'status': 'error', 'message': 'certificate revoked'}


IDENTITY = {'account': 'COMPANY\\test', 'sid': 'S-1-5-21-111-222-333-1000',
            'upn': 'test@company.example', 'source': 'windows_process_token'}


def create_pdf(path, title='DOC X'):
    with pymupdf.open() as p:
        page = p.new_page()
        page.insert_text((72,72), title)
        p.save(path)


def make_draft(src, dest, text):
    with pymupdf.open(src) as p:
        p[0].insert_text((72, 100 + 45*(len(text) % 4)), text)
        p.save(dest, garbage=0, deflate=True)


def make_v2_ad(tmp_path):
    orig, draft = tmp_path / 'original.pdf', tmp_path / 'draft.pdf'
    create_pdf(orig)
    make_draft(orig, draft, 'Sign A')
    signed, method = create_signed_pdf(str(draft), str(orig), str(tmp_path), IDENTITY,
                                        '審核同意', ca_backend=TestADBackend())
    return Path(signed), orig, draft


def rewrite_ledger(src, out, modifier):
    with pymupdf.open(src) as p:
        blob = json.loads(p.embfile_get(EMBEDDED_NAME))
        modifier(blob)
        attachments = [(name, p.embfile_get(name)) for name in p.embfile_names()
                       if name != EMBEDDED_NAME]
        for name in reversed(p.embfile_names()): p.embfile_del(name)
        for name, data in attachments: p.embfile_add(name, data, filename=name)
        p.embfile_add(EMBEDDED_NAME, _canonical_json(blob), filename=EMBEDDED_NAME)
        p.save(out, garbage=4)


def test_first_signoff_invisible_proof_and_original(tmp_path):
    signed, orig, draft = make_v2_ad(tmp_path)
    report = verify_evidence_pdf(str(signed), ca_backend=TestADBackend())
    assert report['valid'] and len(report['events']) == 1
    assert report['events'][0]['method'] == 'windows_ad_session'
    assert not report['all_events_ca']
    with pymupdf.open(signed) as a, pymupdf.open(draft) as b:
        assert a.embfile_get(ORIGINAL_NAME) == orig.read_bytes()
        assert a[0].get_pixmap().samples == b[0].get_pixmap().samples


def test_two_sequential_signers_keep_prior_evidence(tmp_path):
    first, orig, draft = make_v2_ad(tmp_path)
    second_draft = tmp_path / 'second_draft.pdf'
    make_draft(first, second_draft, 'Sign B')
    second, method = create_signed_pdf(str(second_draft), str(first), str(tmp_path),
                                        {**IDENTITY, 'account':'COMPANY\\second'},
                                        '核准', ca_backend=TestADBackend())
    report = verify_evidence_pdf(second, ca_backend=TestADBackend())
    assert report['valid'] and len(report['events']) == 2
    assert [e['account'] for e in report['events']] == ['COMPANY\\test','COMPANY\\second']
    assert report['record']['base_sha256'] == digest(orig.read_bytes())
    assert report['record']['events'][1]['statement']['previous_event_sha256']


def test_final_page_modification_detected(tmp_path):
    first, _, _ = make_v2_ad(tmp_path)
    changed = tmp_path / 'modified.pdf'
    make_draft(first, changed, 'Changed AFTER')
    report = verify_evidence_pdf(str(changed), ca_backend=TestADBackend())
    assert not report['valid'] and not report['current_visible_content_valid']


def test_prior_chain_tampering_detected(tmp_path):
    first, _, _ = make_v2_ad(tmp_path)
    draft = tmp_path / 'second_draft.pdf'
    make_draft(first, draft, 'Second')
    second, _ = create_signed_pdf(str(draft), str(first), str(tmp_path), IDENTITY,
                                  '確認', ca_backend=TestADBackend())
    bad = tmp_path / 'broken.pdf'
    rewrite_ledger(second, bad, lambda x: x['events'][0]['statement'].update({'confirmation':'偽造'}))
    report = verify_evidence_pdf(str(bad), ca_backend=TestADBackend())
    assert not report['valid']
    assert any('上一筆' in e for e in report['events'][1]['errors'])


def test_CA_signature_protects_canonical_statement(tmp_path):
    orig, draft = tmp_path / 'ca.pdf', tmp_path / 'draft.pdf'
    create_pdf(orig)
    make_draft(orig, draft, 'CA')
    backend = _CABackend()
    signed, method = create_signed_pdf(str(draft), str(orig), str(tmp_path), IDENTITY,
                                       '核准', ca_backend=backend)
    assert method.startswith('CA')
    assert verify_evidence_pdf(signed, ca_backend=backend)['valid']
    bad = tmp_path / 'forged.pdf'
    rewrite_ledger(signed, bad, lambda m: m['events'][0]['statement'].update({'confirmation':'不同意'}))
    assert not verify_evidence_pdf(str(bad), ca_backend=backend)['valid']


def test_invalid_certificate_never_silently_falls_back(tmp_path):
    orig, draft = tmp_path / 'test.pdf', tmp_path / 'draft.pdf'
    create_pdf(orig); make_draft(orig,draft,'A')
    with pytest.raises(RuntimeError, match='政策禁止降級'):
        create_signed_pdf(str(draft), str(orig), str(tmp_path), IDENTITY,
                          '已審閱', ca_backend=TestBadCertBackend())


def test_stripped_previous_ledger_rejected(tmp_path):
    first, orig, _ = make_v2_ad(tmp_path)
    unproven = tmp_path / 'stripped.pdf'
    with pymupdf.open(first) as doc:
        doc.embfile_del(EMBEDDED_NAME)
        doc.save(unproven)
    with pytest.raises(ValueError, match='遺失或改寫'):
        create_signed_pdf(str(unproven), str(first), str(tmp_path), IDENTITY,
                          '核准', ca_backend=TestADBackend())


def test_original_attachment_tampering_detected(tmp_path):
    first, _, _ = make_v2_ad(tmp_path)
    altered = tmp_path / 'base_tampered.pdf'
    with pymupdf.open(first) as doc:
        doc.embfile_del(ORIGINAL_NAME)
        doc.embfile_add(ORIGINAL_NAME, b'forged original PDF', filename=ORIGINAL_NAME)
        doc.save(altered)
    assert not verify_evidence_pdf(str(altered), ca_backend=TestADBackend())['valid']


def test_ca_identity_mismatch_fails_before_output(tmp_path):
    orig, draft = tmp_path / 'c.pdf', tmp_path / 'd.pdf'
    create_pdf(orig); make_draft(orig,draft,'A')
    with pytest.raises(RuntimeError, match='UPN 不符'):
        create_signed_pdf(str(draft), str(orig), str(tmp_path),
            {**IDENTITY, 'upn':'other@company.example'}, '核准', ca_backend=_CABackend())


def test_source_with_legacy_proof_cannot_append(tmp_path):
    first, _, _ = make_v2_ad(tmp_path)
    # Replace v2 with old evidence, checked before accepting the 'new' ledger.
    legacy = tmp_path / 'legacy.pdf'
    with pymupdf.open(first) as pdf:
        pdf.embfile_del(EMBEDDED_NAME)
        pdf.embfile_add('PDFQuickSign.audit.v1.json', b'{}', filename='PDFQuickSign.audit.v1.json')
        pdf.save(legacy)
    draft = tmp_path / 'new.pdf'
    make_draft(legacy,draft,'B')
    with pytest.raises(ValueError, match='舊版'):
        create_signed_pdf(str(draft), str(legacy), str(tmp_path), IDENTITY,
                          '核准', ca_backend=TestADBackend())


def test_idempotence_never_overwrites(tmp_path):
    _, orig, draft = make_v2_ad(tmp_path)
    one, _ = create_signed_pdf(str(draft), str(orig), str(tmp_path), IDENTITY,
                               '審核', ca_backend=TestADBackend())
    two, _ = create_signed_pdf(str(draft), str(orig), str(tmp_path), IDENTITY,
                               '審核', ca_backend=TestADBackend())
    assert one != two and Path(one).exists() and Path(two).exists()
