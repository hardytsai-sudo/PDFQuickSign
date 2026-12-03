import datetime
import hashlib
import threading
import tkinter as tk

import pymupdf
import pytest

from plugin_services import PluginServices
from quick_sign import QuickSign


def make_signed_pdf(tmp_path):
    pytest.importorskip('pyhanko')
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import signers
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Local test')])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(days=1))
            .not_valid_after(now+datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    key_path = tmp_path / 'key.pem'; cert_path = tmp_path / 'cert.pem'
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                            serialization.NoEncryption()))
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    unsigned = tmp_path / 'unsigned.pdf'; signed = tmp_path / 'signed.pdf'
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72,72), 'signed data'); doc.save(unsigned)
    signer = signers.SimpleSigner.load(str(key_path), str(cert_path))
    with unsigned.open('rb') as stream:
        signed.write_bytes(signers.sign_pdf(IncrementalPdfFileWriter(stream),
            signers.PdfSignatureMetadata(field_name='TestSignature'), signer=signer).getvalue())
    return signed


def test_original_signed_pdf_bytes_reach_explicit_binary_provider(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    source = make_signed_pdf(tmp_path); original = source.read_bytes()
    assert b'/ByteRange' in original
    root = tk.Tk(); root.withdraw(); app = QuickSign(root, dnd_available=False)
    provider = PluginServices(app, 'provider'); consumer = PluginServices(app, 'consumer')
    received = []; results = []
    try:
        assert app.add_file(str(source)); app.on_tab()
        snapshot = consumer.read_original_pdf()
        def handle(op, request, cancel, attachments):
            received.append(attachments['document'])
            return {'sha256':hashlib.sha256(attachments['document']).hexdigest()}
        provider.register_async_service('example.workflow_v1', handle, accept_binary=True)
        assert consumer.describe_service('example.workflow_v1')['accept_binary'] is True
        consumer.invoke_service_async('example.workflow_v1','prepare',{},results.append,results.append,
            document_token=snapshot['document']['token'], attachments={'document':snapshot['pdf_bytes']})
        for thread in threading.enumerate():
            if thread.name == 'PDFQS-plugin-consumer': thread.join(3)
        consumer._poll()
        assert received == [original] and results == [{'sha256':snapshot['sha256']}]
        assert source.read_bytes() == original and app._plugin_binary_budget['used'] == 0
    finally:
        provider.close(); consumer.close()
        for item in app.files.values(): item['doc'].close()
        root.destroy(); app.attachment_cache.cleanup(); app.editor_cache.cleanup()


def test_binary_service_rejects_unsupported_types_and_budget(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    root = tk.Tk(); root.withdraw(); app = SimpleNamespace(root=root)
    provider = PluginServices(app, 'provider'); consumer = PluginServices(app, 'consumer')
    try:
        provider.register_async_service('demo.no_binary', lambda op, data, cancel: {})
        with pytest.raises(ValueError, match='不接受'):
            consumer.invoke_service_async('demo.no_binary','run',{},lambda v:None,lambda e:None,
                                          attachments={'document':b'data'})
        provider.register_async_service('demo.binary', lambda op, data, cancel, binary: {}, accept_binary=True)
        with pytest.raises(ValueError, match='不可變'):
            consumer.invoke_service_async('demo.binary','run',{},lambda v:None,lambda e:None,
                                          attachments={'document':bytearray(b'data')})
        app._plugin_binary_budget = {'lock':threading.Lock(), 'used':128*1024*1024-1}
        with pytest.raises(RuntimeError, match='額度'):
            consumer.invoke_service_async('demo.binary','run',{},lambda v:None,lambda e:None,
                                          attachments={'document':b'xx'})
        assert app._plugin_binary_budget['used'] == 128*1024*1024-1 and not provider.has_service_calls()
    finally:
        provider.close(); consumer.close(); root.destroy()


def test_binary_budget_is_held_until_cancelled_handler_returns(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    root = tk.Tk(); root.withdraw(); app = SimpleNamespace(root=root)
    provider = PluginServices(app, 'provider'); consumer = PluginServices(app, 'consumer')
    ready = threading.Event(); release = threading.Event(); outcomes = []
    try:
        def handle(op, payload, cancel, binary):
            ready.set(); release.wait(4); return {'ok':True}
        provider.register_async_service('demo.binary', handle, accept_binary=True)
        job = consumer.invoke_service_async('demo.binary', 'run', {}, outcomes.append, outcomes.append,
            on_cancelled=lambda:outcomes.append('cancelled'), attachments={'document':b'abc'})
        assert ready.wait(2) and app._plugin_binary_budget['used'] == 3
        consumer.cancel_job(job)
        assert app._plugin_binary_budget['used'] == 3
        release.set()
        for thread in threading.enumerate():
            if thread.name == 'PDFQS-plugin-consumer': thread.join(3)
        consumer._poll()
        assert outcomes == ['cancelled'] and app._plugin_binary_budget['used'] == 0
    finally:
        release.set(); provider.close(); consumer.close(); root.destroy()
