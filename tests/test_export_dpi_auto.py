import io

import pymupdf
from PIL import Image

from quick_sign import _recommended_export_dpi


def test_auto_dpi_uses_dominant_image_and_defaults_for_vector_page():
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=72, height=72)
        assert _recommended_export_dpi(page) == 300
        image = Image.new('RGB', (140, 140), 'white')
        buf = io.BytesIO()
        image.save(buf, format='PNG')
        page.insert_image(page.rect, stream=buf.getvalue())
        assert _recommended_export_dpi(page) == 150
    finally:
        doc.close()
