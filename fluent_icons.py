"""Microsoft Fluent System Icons, locally bundled under the MIT license."""
from functools import lru_cache
from pathlib import Path
import sys

from PIL import Image

ROOT = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
DIRECTORY = ROOT / 'assets' / 'fluent'


@lru_cache(maxsize=128)
def fluent_icon(name, size=24, color='#173754'):
    path = DIRECTORY / (name + '.png')
    if not path.is_file(): return None
    with Image.open(path) as original:
        alpha = original.convert('RGBA').getchannel('A').resize((size, size), Image.Resampling.LANCZOS)
    image = Image.new('RGBA', (size, size), color)
    image.putalpha(alpha)
    return image
