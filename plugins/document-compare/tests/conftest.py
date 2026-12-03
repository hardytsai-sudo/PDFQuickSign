"""Test bootstrap: add runtime/python to sys.path so bundled deps import."""
import sys
from pathlib import Path

_RT = Path(__file__).resolve().parent.parent / "runtime" / "python"
if _RT.is_dir() and str(_RT) not in sys.path:
    sys.path.insert(0, str(_RT))
