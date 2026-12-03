# -*- coding: utf-8 -*-
"""Reliable entrypoint. Never hide startup errors behind a closing CMD window."""
import datetime
import importlib.util
import logging
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

IS_FROZEN = bool(getattr(sys, "frozen", False))
ROOT = Path(sys.executable if IS_FROZEN else __file__).resolve().parent
LOG_DIR = Path(os.getenv('LOCALAPPDATA') or os.getenv('APPDATA') or Path.home()) / 'PDFQuickSign'
LOG_FILE = LOG_DIR / 'startup.log'



def _configure_bundled_tcl():
    """Locate Tcl/Tk resources in PyInstaller onedir bundles before Tk imports."""
    if not IS_FROZEN:
        return
    bundle = Path(getattr(sys, '_MEIPASS', ROOT / '_internal'))
    for env_name, choices, sentinel in (
        ('TCL_LIBRARY', ('_tcl_data', 'tcl8.6', 'lib/tcl8.6'), 'init.tcl'),
        ('TK_LIBRARY', ('_tk_data', 'tk8.6', 'lib/tk8.6'), 'tk.tcl'),
    ):
        for rel in choices:
            candidate = bundle / rel
            if (candidate / sentinel).is_file():
                os.environ[env_name] = str(candidate)
                break

_configure_bundled_tcl()

def _show_error(title, detail):
    try:
        import tkinter as tk
        from tkinter import messagebox
        window = tk.Tk()
        window.withdraw()
        messagebox.showerror(title, detail, parent=window)
        window.destroy()
    except Exception:
        print(f'{title}\n{detail}', file=sys.stderr)


def _pip_install(packages, timeout=120):
    result = subprocess.run(
        [sys.executable, '-m', 'pip', 'install', *packages],
        capture_output=True, text=True, errors='replace', timeout=timeout)
    if result.returncode:
        logging.error('Package install failed: %s\n%s\n%s', packages, result.stdout, result.stderr)
        return False
    import site
    try:
        site.addsitedir(site.getusersitepackages())
    except Exception:
        pass
    importlib.invalidate_caches()
    return True


def _install_if_needed():
    # Frozen EXEs must never invoke pip or require a Python installation.
    if IS_FROZEN:
        return
    required = [('pymupdf', 'PyMuPDF>=1.25,<2'), ('PIL', 'Pillow>=10,<13')]
    missing = [package for module, package in required if importlib.util.find_spec(module) is None]
    if missing:
        print('安裝 PDF 必要套件中...', flush=True)
        if not _pip_install(missing):
            raise RuntimeError('PDF 必要套件安裝失敗，請確認網路連線及 Python 版本。')
    if os.name == 'nt':
        # Drag-and-drop is not optional for the promised Outlook workflow.
        # Retry if it is missing; V5's silent permanent "failed" marker is gone.
        if importlib.util.find_spec('tkinterdnd2') is None:
            print('初次安裝拖放支援元件中...', flush=True)
            if not _pip_install(['tkinterdnd2>=0.6.4,<0.8'], timeout=120):
                logging.error('Direct drag-and-drop unavailable: tkinterdnd2 install failed')
        # Outlook COM / pywin32 is optional and MUST NOT install at GUI startup.
        # The separate Outlook component handles those dependencies on demand.


def _record_install_path():
    # Preserve the single, stable install folder and EXE path for Outlook.
    # This is deliberately per-user and never modifies Outlook security settings.
    if os.name == 'nt':
        try:
            import winreg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\PDFQuickSign') as key:
                winreg.SetValueEx(key, 'InstallPath', 0, winreg.REG_SZ, str(ROOT))
                if IS_FROZEN:
                    winreg.SetValueEx(key, 'ExePath', 0, winreg.REG_SZ, str(Path(sys.executable).resolve()))
        except OSError:
            logging.exception('Could not register QuickSign folder for Outlook macro')



def _self_test():
    """Check ONLY the always-on core; optional workers are independently tested."""
    import importlib
    try:
        from package_profile import has_feature
        core_modules = ['pymupdf', 'PIL.Image', 'tkinterdnd2', 'win32cred',
                        'quick_sign', 'certificate_gateway', 'component_gateway',
                        'signing_gateway', 'pdf_editor_core', 'pdf_editor_gui']
        if has_feature('outlook'):
            core_modules.append('outlook_gateway')
        for name in core_modules:
            importlib.import_module(name)
        from component_gateway import _command
        if IS_FROZEN:
            signing = Path(_command('signing')[0])
            if not signing.is_file():
                raise RuntimeError('Missing isolated Windows CA signing worker')
            if has_feature('outlook'):
                import outlook_integration
                for resource in (outlook_integration.source_path(),
                                 outlook_integration.probe_source_path(),
                                 outlook_integration.strong_name_key_path()):
                    if not resource.is_file():
                        raise RuntimeError('Missing bundled Outlook add-in resource: ' + str(resource))
        import pymupdf
        with pymupdf.open() as doc:
            doc.new_page(width=72, height=72)
            assert len(doc.tobytes()) > 100
        from tkinterdnd2 import TkinterDnD
        root = TkinterDnD.Tk()
        root.withdraw()
        root.update_idletasks()
        root.destroy()
        # Avoid loading pyHanko and Outlook COM for startup self-test.
        for forbidden in ('pyhanko', 'win32com.client'):
            if forbidden in sys.modules:
                raise RuntimeError('Optional component loaded into core: ' + forbidden)
        logging.info('Core Windows EXE self-test PASSED')
        return 0
    except Exception:
        logging.exception('Core Windows EXE self-test FAILED')
        _show_error('PDFQuickSign 核心元件驗證失敗', f'請查看診斷：\n{LOG_FILE}')
        return 2


def _plugin_self_test(include_mermaid=False):
    """Exercise the frozen host with isolated documents and user settings."""
    import json
    import shutil
    import tempfile
    import tkinter as tk
    import uuid
    import pymupdf
    import plugin_lifecycle
    import quick_sign
    QuickSign = quick_sign.QuickSign
    original_root = QuickSign._plugin_root
    original_error, original_warning = quick_sign.messagebox.showerror, quick_sign.messagebox.showwarning
    original_save_dialog = quick_sign.filedialog.asksaveasfilename
    previous_env = {name:os.environ.get(name) for name in ('LOCALAPPDATA', 'APPDATA')}
    root = app = None
    prior_locks = set(plugin_lifecycle._runtime_locks)
    prior_modules = set(sys.modules)
    try:
        with tempfile.TemporaryDirectory(prefix='PDFQuickSign_plugin_selftest_') as temp:
            base = Path(temp)
            for name in previous_env:
                os.environ[name] = str(base / 'settings')
            QuickSign._plugin_root = lambda self: base / 'plugins'
            source = base / 'source.pdf'
            with pymupdf.open() as doc:
                doc.new_page().insert_text((20, 30), 'source')
                doc.save(source)
            original = source.read_bytes()
            second = base / 'second.pdf'
            with pymupdf.open() as doc:
                doc.new_page().insert_text((20, 30), 'second source')
                doc.save(second)
            second_original = second.read_bytes()
            with pymupdf.open() as doc:
                doc.new_page().insert_text((20, 30), 'plugin result')
                result_bytes = doc.tobytes()
            fixture = base / 'result.pdf'; fixture.write_bytes(result_bytes)
            plugin_id = 'selftest_' + uuid.uuid4().hex
            folder = base / 'plugins' / plugin_id; folder.mkdir(parents=True)
            (folder / 'plugin.json').write_text(json.dumps({'id':plugin_id, 'name':'Self-test',
                'version':'1', 'api_version':1, 'entry':'plugin.py', 'commands':[
                    {'id':command,'label':command,'group':'document','requires':'pdf'}
                    for command in ('run','multi')]}), encoding='utf-8')
            (folder / 'plugin.py').write_text(
                'from pathlib import Path\nclass Plugin:\n'
                ' def __init__(self,host): self.host=host\n'
                ' def run_command(self,command):\n'
                f'  data=Path({str(fixture)!r}).read_bytes()\n'
                '  if command=="multi":\n'
                '   documents=self.host.list_open_documents()\n'
                '   snapshots=self.host.read_open_pdf_snapshots(documents)\n'
                '   sources=[{"path":s["document"]["path"],"token":s["document"]["token"],"revision":s["revision"]} for s in snapshots]\n'
                '   self.host.open_pdf_bytes_result_for_sources(data,sources,self.host.current_document()["token"])\n'
                '  else:\n'
                '   snapshot=self.host.read_pdf_snapshot()\n'
                '   self.host.open_pdf_bytes_result(data,snapshot["document"]["token"],snapshot["revision"])\n'
                'def create_plugin(host,parent): return Plugin(host)\n', encoding='utf-8')
            if include_mermaid:
                from plugin_host import discover_plugins
                shipped_specs, _ = discover_plugins(ROOT / 'plugins')
                shipped = next((spec.folder for spec in shipped_specs if spec.id == 'mermaid-studio'), None)
                if shipped is None:
                    raise RuntimeError('The packaged Mermaid plugin is missing')
                shutil.copytree(shipped, base / 'plugins' / 'mermaid',
                                ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
            def fail_dialog(*args, **kwargs):
                raise RuntimeError('Plugin self-test encountered a dialog')
            quick_sign.messagebox.showerror = fail_dialog
            quick_sign.messagebox.showwarning = fail_dialog
            root = tk.Tk(); root.withdraw()
            app = QuickSign(root, dnd_available=False)
            try:
                if not app.add_file(str(source)): raise RuntimeError('Could not open isolated source PDF')
                if not app.add_file(str(second)): raise RuntimeError('Could not open second isolated source PDF')
                app.on_tab()
                app._invoke_plugin_command(plugin_id, 'multi')
                multi = [path for path in app.files if path not in (str(source), str(second))]
                if len(multi) != 1:
                    raise RuntimeError('Plugin multi-source command did not open its result')
                multi_item = app.files[multi[0]]
                if (not multi_item.get('unsigned_edit_document') or multi_item.get('saved') or
                        source.read_bytes() != original or second.read_bytes() != second_original or
                        Path(multi[0]).read_bytes() != result_bytes):
                    raise RuntimeError('Plugin multi-source result validation failed')
                app.tabs.select(app.files[str(source)]['tab']); app.on_tab()
                app._invoke_plugin_command(plugin_id, 'run')
                results = [path for path in app.files if path not in (str(source), str(second), multi[0])]
                if len(results) != 1: raise RuntimeError('Plugin command did not open its result')
                item = app.files[results[0]]
                if (not item.get('unsigned_edit_document') or item.get('saved') or
                        source.read_bytes() != original or Path(results[0]).read_bytes() != result_bytes):
                    raise RuntimeError('Plugin result or source validation failed')
                if include_mermaid:
                    if not app.open_document_tool('mermaid'):
                        raise RuntimeError('Could not open packaged Mermaid plugin')
                    app.on_tab()
                    states = [(tab, state) for tab, state in app._plugin_tabs.items()
                              if state['id'] == 'mermaid-studio']
                    if len(states) != 1: raise RuntimeError('Mermaid workspace was not created')
                    tab, state = states[0]
                    plugin = state['instance']
                    if not plugin.graph or len(plugin.graph.nodes) < 2:
                        raise RuntimeError('Mermaid diagram was not rendered')
                    diagram = base / 'diagram.mmd'
                    if not plugin.save(diagram) or not diagram.is_file() or not diagram.with_suffix('.studio.json').is_file():
                        raise RuntimeError('Mermaid local save failed')
                    svg = base / 'diagram.svg'
                    quick_sign.filedialog.asksaveasfilename = lambda **kwargs: str(svg)
                    plugin.export_svg()
                    if not svg.is_file() or '<svg' not in svg.read_text(encoding='utf-8'):
                        raise RuntimeError('Mermaid SVG export failed')
                    if not app._close_plugin(tab): raise RuntimeError('Mermaid workspace failed to close')
                root.update_idletasks()
            finally:
                for item in app.files.values(): item['doc'].close()
                root.destroy()
                app.attachment_cache.cleanup(); app.editor_cache.cleanup()
                root = app = None
                with plugin_lifecycle._guard:
                    for key in set(plugin_lifecycle._runtime_locks) - prior_locks:
                        plugin_lifecycle._runtime_locks.pop(key).close()
                for name in tuple(sys.modules):
                    if name not in prior_modules and name.startswith('_pdfqs_plugin_'):
                        sys.modules.pop(name, None)
        logging.info('Packaged plugin result self-test PASSED%s', ' (Mermaid included)' if include_mermaid else '')
        return 0
    except Exception:
        logging.exception('Packaged plugin result self-test FAILED')
        return 2
    finally:
        if app is not None:
            for item in app.files.values():
                try: item['doc'].close()
                except Exception: pass
        if root is not None:
            try: root.destroy()
            except Exception: pass
        if app is not None:
            app.attachment_cache.cleanup(); app.editor_cache.cleanup()
        QuickSign._plugin_root = original_root
        quick_sign.messagebox.showerror, quick_sign.messagebox.showwarning = original_error, original_warning
        quick_sign.filedialog.asksaveasfilename = original_save_dialog
        for name, value in previous_env.items():
            if value is None: os.environ.pop(name, None)
            else: os.environ[name] = value

def main():
    startup_clock = time.perf_counter()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=LOG_FILE, level=logging.INFO,
                        format='%(asctime)s %(levelname)s %(message)s',
                        encoding='utf-8', force=True)
    logging.info('Starting PDF Quick Sign from %s; Python %s; frozen=%s', ROOT, sys.version.split()[0], IS_FROZEN)
    if '--self-test' in sys.argv:
        return _self_test()
    if '--plugin-self-test' in sys.argv:
        return _plugin_self_test()
    if '--mermaid-self-test' in sys.argv:
        return _plugin_self_test(include_mermaid=True)
    if '--document-workspace' in sys.argv:
        import argparse
        parser=argparse.ArgumentParser(add_help=False)
        parser.add_argument('--document-workspace',action='store_true')
        parser.add_argument('--source')
        parser.add_argument('--handoff')
        args,_=parser.parse_known_args(sys.argv[1:])
        from document_workspace import main_cli
        main_cli(args.source,args.handoff)
        return 0
    try:
        _record_install_path()
        _install_if_needed()
        logging.info('Startup: environment ready in %.3f seconds', time.perf_counter() - startup_clock)
        from quick_sign import main as app_main
        logging.info('Startup: app imported in %.3f seconds', time.perf_counter() - startup_clock)
        app_main()
        return 0
    except Exception:
        logging.exception('Application launch failed')
        err = traceback.format_exc()
        print(err, file=sys.stderr, flush=True)
        _show_error('PDF 快速簽名工具啟動失敗',
                    f'程式未能啟動。已保留詳細診斷資訊：\n{LOG_FILE}\n\n{err[-1200:]}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
