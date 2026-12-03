import hashlib
import importlib.util
import threading
from pathlib import Path


def test_file_hash_matches_sha256_and_does_not_modify_file(tmp_path):
    path=Path(__file__).resolve().parents[1]/'plugins'/'signature-management'/'service.py'
    spec=importlib.util.spec_from_file_location('signature_management_test',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    source=tmp_path/'file.pdf';source.write_bytes(b'file bytes for comparison')
    original=source.read_bytes()
    assert module.file_hash(source,threading.Event())==hashlib.sha256(original).hexdigest()
    assert source.read_bytes()==original
    cancel=threading.Event();cancel.set()
    assert module.file_hash(source,cancel) is None
