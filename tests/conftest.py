"""pytest conftest: lock Tcl/Tk library paths for batch test runs.

Python 3.14 + Tk 8.6.15 on Windows has a known issue where repeated
tk.Tk() / root.destroy() cycles within the same process cause Tcl to
derive the wrong TK_LIBRARY path (tcl8.6/tk8.6 instead of tcl/tk8.6).
Setting TCL_LIBRARY and TK_LIBRARY explicitly prevents this.

We derive the paths from the tkinter module location without creating
a Tk instance, so no Tcl state is polluted at import time. An autouse
fixture re-asserts the env vars before every test to guard against
monkeypatch or other tests clearing them.
"""
import os

import pytest


def _find_tcl_tk_dirs():
    """Locate the tcl8.6 and tk8.6 data directories for this Python install."""
    import tkinter
    tkinter_dir = os.path.dirname(os.path.abspath(tkinter.__file__))
    # tkinter lives in <python>/Lib/tkinter; tcl data lives in <python>/tcl
    lib_dir = os.path.dirname(tkinter_dir)          # <python>/Lib
    python_root = os.path.dirname(lib_dir)          # <python>
    candidates = [os.path.join(python_root, 'tcl')]
    # Fallback: walk up from tkinter until we find a sibling 'tcl' dir
    d = tkinter_dir
    for _ in range(6):
        parent = os.path.dirname(d)
        if parent == d:
            break
        candidates.append(os.path.join(parent, 'tcl'))
        d = parent

    for tcl_base in candidates:
        if not os.path.isdir(tcl_base):
            continue
        tcl_dir = None
        tk_dir = None
        for entry in os.listdir(tcl_base):
            full = os.path.join(tcl_base, entry)
            if not os.path.isdir(full):
                continue
            if entry.startswith('tcl') and os.path.isfile(os.path.join(full, 'init.tcl')):
                tcl_dir = full
            elif entry.startswith('tk') and os.path.isfile(os.path.join(full, 'tk.tcl')):
                tk_dir = full
        if tcl_dir and tk_dir:
            return tcl_dir, tk_dir
    return None, None


_TCL_DIR, _TK_DIR = _find_tcl_tk_dirs()

# Force-set at import time (before any test creates a Tk instance).
if _TCL_DIR:
    os.environ['TCL_LIBRARY'] = _TCL_DIR
if _TK_DIR:
    os.environ['TK_LIBRARY'] = _TK_DIR


@pytest.fixture(autouse=True)
def _restore_tcl_tk_env():
    """Re-assert TCL_LIBRARY / TK_LIBRARY before every test.

    Guards against tests that monkeypatch or delete environment
    variables, and against Tcl internal state drift after repeated
    interpreter create/destroy cycles within the same process.
    """
    if _TCL_DIR:
        os.environ['TCL_LIBRARY'] = _TCL_DIR
    if _TK_DIR:
        os.environ['TK_LIBRARY'] = _TK_DIR
    yield
