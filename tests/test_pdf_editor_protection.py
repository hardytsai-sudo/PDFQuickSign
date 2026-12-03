import pymupdf
import pytest

from pdf_editor_core import assert_unsigned


def test_empty_user_password_encryption_is_not_silently_bypassed(tmp_path):
    source = tmp_path / 'protected.pdf'
    with pymupdf.open() as doc:
        doc.new_page().insert_text((40, 60), 'protected')
        doc.save(source, encryption=pymupdf.PDF_ENCRYPT_AES_256,
                 owner_pw='owner-password', user_pw='')

    with pytest.raises(ValueError, match='加密或編輯權限保護'):
        assert_unsigned(source)
