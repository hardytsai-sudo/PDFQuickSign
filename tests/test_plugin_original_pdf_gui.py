import datetime
import hashlib
import os
import tkinter as tk
from io import BytesIO

import pymupdf
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign import signers
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko_certvalidator import ValidationContext

from plugin_services import PluginServices
from quick_sign import QuickSign


def make_signed_pdf(tmp_path):
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Local test only')])
    now=datetime.datetime.now(datetime.timezone.utc)
    cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(days=1))
          .not_valid_after(now+datetime.timedelta(days=1)).sign(key,hashes.SHA256()))
    key_path=tmp_path/'test-key.pem';cert_path=tmp_path/'test-cert.pem'
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    unsigned=tmp_path/'unsigned.pdf';signed=tmp_path/'signed.pdf'
    with pymupdf.open() as doc:doc.new_page().insert_text((72,72),'signed content');doc.save(unsigned)
    signer=signers.SimpleSigner.load(str(key_path),str(cert_path))
    with open(unsigned,'rb') as stream:
        output=signers.sign_pdf(IncrementalPdfFileWriter(stream),
            signers.PdfSignatureMetadata(field_name='TestSignature'),signer=signer)
        signed.write_bytes(output.getvalue())
    return signed


def test_exact_signed_pdf_bytes_and_edit_protection(tmp_path):
    signed=make_signed_pdf(tmp_path);original=signed.read_bytes()
    assert b'/ByteRange' in original
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    service=PluginServices(app,'signed-test')
    try:
        assert app.add_file(str(signed));app.on_tab()
        data=service.read_original_pdf()
        assert data['pdf_bytes']==original
        assert data['sha256']==hashlib.sha256(original).hexdigest()
        sig=PdfFileReader(BytesIO(data['pdf_bytes'])).embedded_signatures[0]
        status=validate_pdf_signature(sig,signer_validation_context=ValidationContext(trust_roots=[],allow_fetching=False))
        assert status.intact and status.valid
        assert service.read_original_pdf(expected_document_token=data['document']['token'],
                                         expected_sha256=data['sha256'])['pdf_bytes']==original
        item=app.files[str(signed)]
        item['positions']={0:[{'type':'signature'}]}
        with pytest.raises(RuntimeError,match='尚未套用'):service.read_original_pdf()
        item['positions']={};item['unsigned_edit_document']=True
        with pytest.raises(RuntimeError,match='工作稿'):service.read_original_pdf()
        item['unsigned_edit_document']=False
        item['doc'][0].insert_text((72,120),'changed')
        with pytest.raises(RuntimeError,match='未保存'):service.read_original_pdf()
        assert signed.read_bytes()==original
    finally:
        service.close()
        for item in app.files.values():item['doc'].close()
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()


def test_expected_hash_rejects_disk_change_even_if_metadata_is_restored(tmp_path):
    source=tmp_path/'source.pdf'
    with pymupdf.open() as doc:
        doc.new_page();doc.set_metadata({'title':'AAAAA'});doc.save(source)
    root=tk.Tk();root.withdraw();app=QuickSign(root,dnd_available=False)
    service=PluginServices(app,'source-test')
    try:
        assert app.add_file(str(source));app.on_tab()
        first=service.read_original_pdf()
        info=source.stat();original=source.read_bytes()
        changed=original.replace(b'AAAAA',b'BBBBB')
        assert changed != original and len(changed)==len(original)
        with open(source,'r+b') as stream:stream.write(changed)
        os.utime(source,ns=(info.st_atime_ns,info.st_mtime_ns))
        with pytest.raises(RuntimeError,match='變更|不一致'):
            service.read_original_pdf(expected_document_token=first['document']['token'],
                                      expected_sha256=first['sha256'])
    finally:
        service.close()
        for item in app.files.values():item['doc'].close()
        root.destroy();app.attachment_cache.cleanup();app.editor_cache.cleanup()
