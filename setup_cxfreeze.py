"""cx_Freeze build for PDFQuickSign.

This intentionally uses a normal multi-file distribution. Optional features
are excluded at build time from the signing-only profile.
"""
import os
from pathlib import Path

from cx_Freeze import Executable, setup


ROOT = Path(__file__).resolve().parent
ROLE = os.environ.get("PDFQS_BUILD_ROLE", "main")
FLAVOR = os.environ.get("PDFQS_BUILD_FLAVOR", "full").lower()
if FLAVOR not in {"full", "signing-only"}:
    raise RuntimeError(f"Unknown PDFQS_BUILD_FLAVOR: {FLAVOR}")
RELEASE_ROOT = Path(os.environ.get(
    "PDFQS_RELEASE_ROOT", ROOT / "Release_cxfreeze" / "PDFQuickSign"))
ROLES = {
    "main": {
        "script": "launcher.py", "base": "gui", "name": "PDFQuickSign.exe",
        "output": RELEASE_ROOT,
        "files": [(ROOT / "PDFQuickSign.ico", "PDFQuickSign.ico"),
                  (ROOT / "assets" / "fluent", "assets/fluent")],
        "packages": ["PIL", "pymupdf", "pypdf", "tkinterdnd2",
                     "cryptography", "asn1crypto"],
        "includes": ["quick_sign", "theme_icons", "component_gateway", "certificate_gateway",
                     "signing_gateway", "pdf_editor_core", "pdf_editor_gui",
                       "pdf_editor_advanced", "signature_metadata", "package_profile",
                       "plugin_host", "plugin_services",
                       "difflib", "csv", "xml.etree.ElementTree", "pdfquick_icons", "win32cred"],
    },
    "signing": {
        "script": "signing_worker.py", "base": "gui",
        "name": "PDFQuickSign.Signing.exe",
        "output": RELEASE_ROOT / "components" / "signing",
        "files": [(ROOT / "signing", "signing")],
        "packages": ["PIL", "pymupdf", "pypdf", "pyhanko",
                     "pyhanko_certvalidator", "cryptography", "asn1crypto"],
        "includes": ["windows_ca", "windows_cng_signer", "signature_verification",
                     "signature_metadata"],
    },
    "outlook": {
        "script": "outlook_worker.py", "base": None,
        "name": "PDFQuickSign.Outlook.exe",
        "output": RELEASE_ROOT / "components" / "outlook",
        "files": [(ROOT / "outlook_addin", "outlook_addin")],
        "packages": ["win32com", "pythoncom", "pywintypes"],
        "includes": ["outlook_bridge", "outlook_integration", "outlook_import",
                     "signing_gateway", "component_gateway"],
    },
}
if ROLE not in ROLES:
    raise RuntimeError(f"Unknown PDFQS_BUILD_ROLE: {ROLE}")
role = ROLES[ROLE]

if ROLE == "main":
    profile = "package-profile-full.json" if FLAVOR == "full" else "package-profile-signing.json"
    role["files"].extend([
        (ROOT / profile, "package-profile.json"),
        (ROOT / "outlook_addin", "outlook_addin"),
        (ROOT / "assets" / "icons_transparent", "assets/icons_transparent"),
    ])
    role["packages"].extend(["win32com", "pythoncom", "pywintypes"])
    role["includes"].extend([
        "outlook_gateway", "outlook_integration", "outlook_bridge", "outlook_import",
    ])
    if FLAVOR == "full":
        role["files"].extend([
            (ROOT / "plugins", "plugins"),
            (ROOT / "assets" / "tessdata", "assets/tessdata"),
        ])
        role["packages"].extend(["cryptography", "asn1crypto"])
        role["includes"].extend([
            "pdf_signature_explorer", "document_workspace", "document_workspace_ui",
            "plugin_library", "ai_ocr_gateway",
        ])

build_exe_options = {
    "build_exe": str(role["output"]),
    "include_files": [(str(source), target) for source, target in role["files"]],
    "packages": role["packages"],
    "includes": role["includes"],
    "excludes": ["pytest", "unittest", "PyInstaller", "Nuitka", "cx_Freeze"],
    "include_msvcr": True,
    "optimize": 1,
}
if ROLE == "main" and FLAVOR == "signing-only":
    build_exe_options["excludes"].extend([
        "document_workspace", "document_workspace_ui", "ai_ocr_gateway", "plugin_library",
        "pyhanko", "pyhanko_certvalidator",
        "lxml",
    ])
if ROLE == "signing":
    build_exe_options["excludes"].extend(["tkinter", "PIL.ImageTk", "PIL.ImageWin"])

icon = str(ROOT / "PDFQuickSign.ico") if (ROOT / "PDFQuickSign.ico").is_file() else None

setup(
    name="PDFQuickSign",
    version="2026.11.26",
    description="PDF 快速簽名工具",
    options={"build_exe": build_exe_options},
    executables=[Executable(role["script"], base=role["base"],
                            target_name=role["name"], icon=icon)],
)
