"""PDFQuickSign per-release SOURCE review gate (no execution of submitted code).

Tracks only text source files, never .exe, .snk, .pfx, settings or private keys.
A previous version is authoritative ONLY after explicit operator approval.
"""
from __future__ import annotations

import argparse
import datetime as dt
import difflib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import zipfile

AUDIT_DIR = '.pdfqs_version_audit'
SOURCE_EXTENSIONS = {'.py', '.ps1', '.bat', '.cmd', '.spec', '.cs'}
IGNORE_DIRS = {
    '.git', '.build_venv', '.venv', '__pycache__', 'build', 'dist', 'release',
    'node_modules', AUDIT_DIR, '.pytest_cache', 'r25_update', 'references',
    '_internal', 'tests', 'diagnostics',  # Generated bundles and test/probe code are not release source.
}
CRITICAL = {'quick_sign.py', 'launcher.py'}
MAX_PER_FILE = 1_500_000
MAX_TOTAL = 24_000_000
MAX_COUNT = 350
MAX_DIFF_BYTES = 450_000
RISK_RE = re.compile(
    r'(?:subprocess|os\.system\s*\(|shell\s*=\s*True|winreg|regasm|'
    r'certreq|certutil|ctypes|CreateProcess|ShellExecute|'
    r'PrivateKey|private_key|powershell|pyinstaller|'
    r'outlook.*\.Send\s*\(|eval\s*\(|exec\s*\()', re.IGNORECASE)
EXCLUDE_FILE_RE = re.compile(r'^(?:test_.*\.py|quick_sign_R\d+_payload\.py)$', re.IGNORECASE)
CORE_NAMES = {
    'launcher.py', 'quick_sign.py', 'adobe_signature.py', 'audit_evidence.py',
    'certificate_bootstrap.py', 'component_gateway.py', 'document_workspace.py',
    'document_workspace_ui.py', 'office_native.py', 'outlook_bridge.py',
    'outlook_gateway.py', 'outlook_import.py', 'outlook_integration.py',
    'outlook_regasm.py', 'outlook_worker.py', 'parallel_merge.py',
    'pdf_editor_advanced.py', 'pdf_editor_core.py', 'pdf_editor_gui.py',
    'pdf_signature_explorer.py', 'pdfquick_icons.py', 'pdfquick_paths.py',
    'signature_verification.py', 'signing_gateway.py', 'signing_worker.py',
    'signoff_v2.py', 'windows_ca.py', 'windows_cng_signer.py',
}
SENSITIVE_NAMES = {'launcher.py', 'signing_worker.py', 'signing_gateway.py',
                   'windows_ca.py', 'windows_cng_signer.py', 'certificate_bootstrap.py',
                   'outlook_integration.py', 'outlook_gateway.py', 'outlook_worker.py',
                   'component_gateway.py', 'adobe_signature.py'}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_rel(name: str) -> str | None:
    name = name.replace('\\', '/')
    if name.startswith('/') or re.match(r'^[A-Za-z]:', name):
        return None
    parts = PurePosixPath(name).parts
    if not parts or any(p in ('', '.', '..') for p in parts):
        return None
    if any(p.lower() in IGNORE_DIRS for p in parts[:-1]):
        return None
    if len(parts) > 4 or PurePosixPath(name).suffix.lower() not in SOURCE_EXTENSIONS:
        return None
    if EXCLUDE_FILE_RE.fullmatch(parts[-1]):
        return None
    return '/'.join(parts)


def read_tree(root: Path) -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    size = 0
    for dirpath, dirs, filenames in os.walk(root):
        base = Path(dirpath)
        rel_parts = base.relative_to(root).parts
        if len(rel_parts) >= 4:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d.lower() not in IGNORE_DIRS and not (base / d).is_symlink()]
        for filename in filenames:
            path = base / filename
            rel = safe_rel(path.relative_to(root).as_posix())
            if not rel or path.is_symlink():
                continue
            if path.stat().st_size > MAX_PER_FILE:
                raise RuntimeError(f'Source file exceeds review limit: {rel}')
            data = path.read_bytes()
            size += len(data)
            if size > MAX_TOTAL or len(result) >= MAX_COUNT:
                raise RuntimeError('Source review capacity exceeded; narrow the source tree')
            result[rel] = data
    return result


def read_zip(archive: Path) -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    size = 0
    with zipfile.ZipFile(archive) as z:
        candidates = [(info, safe_rel(info.filename)) for info in z.infolist() if not info.is_dir()]
        # Strip one common top directory when the zip contains a source project folder.
        paths = [n for _, n in candidates if n]
        if not any(p in paths for p in CRITICAL):
            prefix = {p.split('/')[0] for p in paths if '/' in p}
            if len(prefix) == 1:
                leader = next(iter(prefix)) + '/'
                stripped = [(i, safe_rel(n[len(leader):]) if n and n.startswith(leader) else n)
                            for i, n in candidates]
                if any(n in CRITICAL for _, n in stripped):
                    candidates = stripped
        for info, name in candidates:
            if not name:
                continue
            if info.file_size > MAX_PER_FILE or info.compress_size > MAX_TOTAL:
                raise RuntimeError(f'Reference source too large: {name}')
            if name in result:
                raise RuntimeError(f'Duplicate reference filename: {name}')
            data = z.read(info)
            size += len(data)
            if size > MAX_TOTAL or len(result) >= MAX_COUNT:
                raise RuntimeError('Reference ZIP exceeds source review capacity')
            result[name] = data
    return result


def sources_from(path: Path) -> dict[str, bytes]:
    if path.is_dir():
        return read_tree(path)
    if path.is_file() and path.suffix.lower() == '.zip':
        return read_zip(path)
    raise RuntimeError('Reference must be an existing source directory or .zip archive')


def validate_sources(sources: dict[str, bytes], baseline=False):
    missing = CRITICAL - set(sources)
    if missing:
        raise RuntimeError('Missing required source files: ' + ', '.join(sorted(missing)))
    failures = []
    for path, data in sources.items():
        if path.endswith('.py'):
            try:
                compile(data, path, 'exec')
            except (SyntaxError, UnicodeError) as exc:
                failures.append(f'{path}: {exc}')
    if failures:
        raise RuntimeError(('Baseline' if baseline else 'Current') +
                           ' Python syntax failed: ' + '\n'.join(failures[:12]))


def fingerprint(sources: dict[str, bytes]) -> str:
    serial = [(k, sha(v)) for k, v in sorted(sources.items())]
    return sha(json.dumps(serial, separators=(',', ':'), ensure_ascii=False).encode('utf-8'))


def atomic_json(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temp, path)


def store_sources(folder: Path, sources: dict[str, bytes], label: str, status: str):
    if folder.exists():
        raise RuntimeError(f'Destination already exists: {folder}')
    folder.mkdir(parents=True)
    for relative, data in sources.items():
        dest = folder / Path(relative)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    atomic_json(folder / 'manifest.json', {
        'schema': 'pdfquicksign.sourceaudit.v1',
        'created_at': dt.datetime.now(dt.timezone.utc).isoformat(),
        'label': label,
        'status': status,
        'fingerprint': fingerprint(sources),
        'file_count': len(sources),
        'files': {k: sha(v) for k, v in sorted(sources.items())},
    })


def load_stored(folder: Path) -> tuple[dict[str, bytes], dict]:
    metadata = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    if metadata.get('schema') != 'pdfquicksign.sourceaudit.v1':
        raise RuntimeError('Unrecognized baseline manifest; stop')
    result = {}
    for relative, digest in metadata['files'].items():
        if safe_rel(relative) != relative:
            raise RuntimeError('Unsafe path in version baseline')
        path = folder / Path(relative)
        data = path.read_bytes()
        if sha(data) != digest:
            raise RuntimeError('Baseline snapshot integrity mismatch: ' + relative)
        result[relative] = data
    if fingerprint(result) != metadata['fingerprint']:
        raise RuntimeError('Baseline aggregate fingerprint mismatch')
    validate_sources(result, baseline=True)
    return result, metadata


def source_role(path: str) -> str:
    if path in CORE_NAMES:
        return 'application'
    if Path(path).suffix.lower() in {'.bat', '.cmd', '.ps1', '.spec'} or path.startswith(('build_', 'pdfqs_version_audit')):
        return 'build_and_maintenance'
    return 'other_source'


def compare(a: dict[str, bytes], b: dict[str, bytes], old_name: str, new_name: str):
    # Older snapshots may contain generated PyInstaller _internal trees; do not
    # classify those artifacts as new application code.  Keep all real sources.
    a = {k: v for k, v in a.items() if safe_rel(k) == k}
    b = {k: v for k, v in b.items() if safe_rel(k) == k}
    old_keys, new_keys = set(a), set(b)
    changed = sorted(k for k in old_keys & new_keys if a[k] != b[k])
    added, deleted = sorted(new_keys - old_keys), sorted(old_keys - new_keys)
    risky = []
    diff_parts = []
    budget = MAX_DIFF_BYTES
    details = {}
    for path in changed + added + deleted:
        old_lines = a.get(path, b'').decode('utf-8', 'replace').splitlines(keepends=True)
        new_lines = b.get(path, b'').decode('utf-8', 'replace').splitlines(keepends=True)
        fragments = list(difflib.unified_diff(old_lines, new_lines, fromfile=f'{old_name}/{path}',
                                              tofile=f'{new_name}/{path}', n=3))
        plus = [s for s in fragments if s.startswith('+') and not s.startswith('+++')]
        minus = [s for s in fragments if s.startswith('-') and not s.startswith('---')]
        hits = [s.strip()[:180] for s in plus if RISK_RE.search(s)]
        category = 'security_sensitive' if Path(path).name in SENSITIVE_NAMES or hits else 'general'
        if category == 'security_sensitive':
            risky.append(path)
        details[path] = {'added_lines': len(plus), 'removed_lines': len(minus),
                         'role': source_role(path),
                         'classification': category, 'sensitive_additions': hits[:12]}
        chunk = ''.join(fragments).encode('utf-8', 'replace')
        if budget > 0:
            take = chunk[:budget]
            diff_parts.append(take.decode('utf-8', 'ignore'))
            budget -= len(take)
    if budget <= 0:
        diff_parts.append('\n... diff truncated; use historical snapshot for full file review.\n')
    return {
        'added': added, 'removed': deleted, 'changed': changed,
        'sensitive_files': sorted(set(risky)), 'details': details,
        'previous_fingerprint': fingerprint(a), 'current_fingerprint': fingerprint(b),
        'previous_file_count': len(a), 'current_file_count': len(b),
        'scope': 'handwritten Python, C#, and build scripts; excludes bundled libraries and tests',
    }, ''.join(diff_parts)


def write_report(root: Path, previous: dict[str, bytes], current: dict[str, bytes],
                 label: str, report_dir: Path, *, verified: bool = True):
    data, diff = compare(previous, current, label, 'CURRENT')
    report_dir.mkdir(parents=True, exist_ok=True)
    data['baseline_label'] = label
    data['reference_verified'] = bool(verified)
    data['generated_utc'] = dt.datetime.now(dt.timezone.utc).isoformat()
    data['note'] = ('A source-level comparison does not determine whether an EXE is malware, '
                    'and it cannot substitute for AV vendor analysis or runtime testing.')
    atomic_json(report_dir / 'SOURCE_DIFF.json', data)
    (report_dir / 'SOURCE_DIFF.patch').write_text(diff, encoding='utf-8')
    summary = [
        '# PDFQuickSign release source comparison', '',
        f'- Comparison reference: **{label}**',
        f'- Verified previous release: **{"YES" if verified else "NO - investigatory comparison only"}**',
        f'- Previous fingerprint: `{data["previous_fingerprint"]}`',
        f'- Current fingerprint: `{data["current_fingerprint"]}`',
        f'- Changed: **{len(data["changed"])}** / Added: **{len(data["added"])}** / Removed: **{len(data["removed"])}**',
        '- Python syntax: **PASS** (static parse, not runtime test)',
        '', '## Scope',
        'Only maintained application source and build/maintenance scripts are counted.',
        'PyInstaller `_internal`, `tests/`, `diagnostics/`, and top-level `test_*.py` are excluded.',
        'This is a historical code comparison and cannot prove an antivirus detection cause.',
        '', '## Changed code',
    ]
    for role, heading in [('application', 'Application code'),
                          ('build_and_maintenance', 'Build and maintenance scripts'),
                          ('other_source', 'Other source')]:
        subset = [n for n in data['changed'] + data['added'] + data['removed']
                  if data['details'][n]['role'] == role]
        summary += ['', f'## {heading} ({len(subset)})']
        for name in subset:
            summary.append(f'- `{name}` ({"changed" if name in data["changed"] else "added" if name in data["added"] else "removed"})'
                           + (' **review sensitive behavior**' if name in data['sensitive_files'] else ''))
    summary += ['', '## Full list by status']
    for kind, files in [('changed', data['changed']), ('added', data['added']), ('removed', data['removed'])]:
        summary.append(f'### {kind} ({len(files)})')
        if not files:
            summary.append('None')
        for name in files:
            d = data['details'][name]
            summary.append(f'- `{name}` +{d["added_lines"]} / -{d["removed_lines"]}' +
                           (' **security-sensitive change; manual review**' if name in data['sensitive_files'] else ''))
    summary += ['', '## Interpretation',
                'This report identifies changed source, not a specific AV detection cause.',
                'Changes to certificate signing, process launch, Outlook COM and packaging should receive human review.',
                'Do not restore or run quarantined executables without endpoint-security clearance.',
                '', '## Files', '`SOURCE_DIFF.patch` contains the text changes; `SOURCE_DIFF.json` contains structured counts.']
    (report_dir / 'SOURCE_DIFF.md').write_text('\n'.join(summary) + '\n', encoding='utf-8')
    print('REPORT:', report_dir / 'SOURCE_DIFF.md')
    print('PATCH:', report_dir / 'SOURCE_DIFF.patch')
    print('RESULT: changed', len(data['changed']), 'added', len(data['added']),
          'removed', len(data['removed']), 'sensitive', len(data['sensitive_files']))
    return data


def audited_root(root: Path) -> Path:
    if not root.is_dir():
        raise RuntimeError(f'Project path is missing: {root}')
    return root.resolve()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Review PDFQuickSign source changes before every build.')
    parser.add_argument('action', choices=('compare', 'compare-candidate', 'import-baseline', 'record-candidate', 'approve-candidate'))
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--from-path', type=Path)
    parser.add_argument('--label', default='Verified previous release')
    parser.add_argument('--report-dir', type=Path)
    parser.add_argument('--confirmed-tested', action='store_true',
                        help='Operator confirms prior reference was tested and not quarantined')
    parser.add_argument('--security-cleared', action='store_true',
                        help='Operator confirms the staged release passed endpoint-security review')
    args = parser.parse_args(argv)
    try:
        root = audited_root(args.root)
        audit = root / AUDIT_DIR
        baseline = audit / 'approved'
        candidate = audit / 'candidate'
        if args.action == 'import-baseline':
            if not args.from_path or not args.confirmed_tested:
                raise RuntimeError('Use --from-path and --confirmed-tested for a verified previous release')
            if baseline.exists():
                raise RuntimeError('Approved baseline already exists; refusing silent overwrite')
            source = sources_from(args.from_path.resolve())
            validate_sources(source, baseline=True)
            store_sources(baseline, source, args.label, 'APPROVED_BY_OPERATOR')
            print('APPROVED BASELINE IMPORTED:', fingerprint(source))
            return 0
        if args.action == 'approve-candidate':
            if not args.security_cleared:
                raise RuntimeError('Explicit --security-cleared confirmation required')
            if not candidate.is_dir():
                raise RuntimeError('No completed-build candidate snapshot')
            source, meta = load_stored(candidate)
            current = read_tree(root)
            validate_sources(current)
            if fingerprint(source) != fingerprint(current):
                raise RuntimeError('Current source differs from built candidate; do not approve')
            if baseline.exists():
                history = audit / 'history'
                history.mkdir(parents=True, exist_ok=True)
                suffix = dt.datetime.now().strftime('%Y%m%d_%H%M%S')
                dest = history / suffix
                if dest.exists():
                    raise RuntimeError('History timestamp collision')
                os.replace(baseline, dest)
            os.replace(candidate, baseline)
            meta['label'] = args.label
            meta['status'] = 'APPROVED_AFTER_SECURITY_REVIEW'
            atomic_json(baseline / 'manifest.json', meta)
            print('CANDIDATE APPROVED AS NEXT BASELINE:', fingerprint(source))
            return 0
        current = read_tree(root)
        validate_sources(current)
        if args.action == 'compare-candidate':
            if not args.from_path:
                raise RuntimeError('Pass --from-path pointing to an existing candidate folder or ZIP')
            reference = sources_from(args.from_path.resolve())
            common = set(reference) & set(current)
            if not common:
                raise RuntimeError('Candidate has no source files in common with current project')
            # This is deliberately NOT an approved baseline and cannot unlock a build.
            dest = args.report_dir or audit / 'reports' / ('UNVERIFIED_' + dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
            data = write_report(root, reference, current, 'UNVERIFIED: ' + str(args.from_path), dest, verified=False)
            data['shared_files'] = len(common)
            print('UNVERIFIED INVESTIGATION ONLY: shared source files', len(common))
            print('NO baseline approved; NO build authorization issued.')
            return 0
        if args.action == 'record-candidate':
            last = audit / 'last_comparison.json'
            if not last.exists():
                raise RuntimeError('No completed version comparison; refusing build candidate')
            comparison = json.loads(last.read_text(encoding='utf-8'))
            if comparison['current_fingerprint'] != fingerprint(current):
                raise RuntimeError('Project source changed since pre-build comparison; refuse candidate')
            previous, _ = load_stored(baseline)
            if comparison['previous_fingerprint'] != fingerprint(previous):
                raise RuntimeError('Approved baseline changed since comparison')
            if candidate.exists():
                shutil.rmtree(candidate)  # Only our local candidate; never release directory.
            store_sources(candidate, current, args.label, 'CANDIDATE_NOT_SECURITY_CLEARED')
            print('STAGED CANDIDATE:', fingerprint(current))
            print('NOT APPROVED; verify security and actual Windows EXE before promotion')
            return 0
        if not baseline.is_dir():
            raise RuntimeError('NO_PREVIOUS_APPROVED_BASELINE: import the last verified source ZIP/folder first')
        previous, meta = load_stored(baseline)
        dest = args.report_dir or audit / 'reports' / dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        data = write_report(root, previous, current, str(meta['label']), dest)
        if data['sensitive_files']:
            print('REVIEW REQUIRED: security-sensitive source changes; see SOURCE_DIFF.md')
        atomic_json(audit / 'last_comparison.json', {'current_fingerprint': data['current_fingerprint'], 'previous_fingerprint': data['previous_fingerprint']})
        print('SOURCE CHECK PASSED. Antivirus safety/Windows runtime is a separate gate.')
        return 0
    except (RuntimeError, OSError, ValueError, zipfile.BadZipFile) as exc:
        print('SOURCE CHECK BLOCKED:', exc, file=sys.stderr)
        return 5


if __name__ == '__main__':
    raise SystemExit(main())
