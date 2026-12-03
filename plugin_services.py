"""Host-side services for trusted in-process native plugins."""
from __future__ import annotations

import json
import hashlib
import logging
import math
import os
from pathlib import Path
import queue
import tempfile
import threading
import uuid
import time
import io
import zipfile
import re
from contextlib import contextmanager

_SETTINGS_LOCKS = {}
_SETTINGS_LOCKS_GUARD = threading.Lock()
_ACTIVE_WORKERS = {}
_ACTIVE_WORKERS_GUARD = threading.Lock()


def _copy_service_object(value):
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
        if len(encoded) > 65536: raise ValueError('外掛服務資料超過大小限制。')
        result = json.loads(encoded)
        if not isinstance(result, dict): raise ValueError('外掛服務資料必須是物件。')
        return result
    except (TypeError, UnicodeError, RecursionError) as exc:
        raise ValueError('外掛服務資料格式無效。') from exc


def plugin_workers_active(plugin_id):
    """Whether this process still has workers belonging to the plugin."""
    with _ACTIVE_WORKERS_GUARD:
        return bool(_ACTIVE_WORKERS.get(plugin_id))


class PluginServices:
    api_version = 1
    capabilities = ('document.identity', 'document.list_open', 'document.select_open', 'document.editor_selection', 'document.open', 'document.save', 'document.pdf_page_text', 'document.pdf_snapshot', 'document.pdf_multi_snapshot', 'document.pdf_original', 'document.office_original', 'document.pdf_result', 'document.pdf_multi_result', 'document.pdf_bytes_result', 'document.pdf_multi_bytes_result',
                    'settings.json', 'settings.panel', 'settings.categories', 'settings.field_categories', 'secrets.windows_credential_manager', 'events', 'jobs', 'commands', 'commands.preview_group', 'commands.extended_icons', 'commands.external_surface', 'workspace.command_redispatch', 'workspace.file_actions', 'services.local', 'services.requirements', 'services.async', 'services.async_bytes', 'runtime.integrity', 'runtime.bundled', 'runtime.worker_package', 'theme', 'status', 'ai.chat')

    def __init__(self, app, plugin_id, invocation_context=None):
        self.app, self.plugin_id = app, plugin_id
        self.closed = False
        self._subscriptions = []
        self._commands = []
        self._setting_panels = []
        self._provided_services = set()
        self._service_calls = {}
        self._service_calls_lock = threading.Lock()
        self._jobs = {}
        self._job_progress = {}
        self._queue = queue.Queue()
        self._progress_lock = threading.Lock()
        self._pending_progress = {}
        self._poll_id = None
        self._on_idle = None
        self._last_document_notice = object()
        self._invocation_context = None
        self._set_invocation_context(invocation_context)

    def _set_invocation_context(self, value):
        self._invocation_context = json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False)) if value is not None else None

    def get_invocation_context(self):
        """Get validated descriptive editor selection for this invocation, if any."""
        if self.closed:
            raise RuntimeError('外掛已關閉')
        context = self._invocation_context
        if context is None:
            return None
        self.read_pdf_snapshot(expected_revision=context['revision'],
                               expected_document_token=context['document_token'])
        return json.loads(json.dumps(context, ensure_ascii=False, allow_nan=False))

    def current_document(self):
        return self._document_info(self.app._plugin_last_document)

    def _document_info(self, path):
        if not path or not os.path.isfile(path): return None
        item = self.app.files.get(path) or self.app.office_files.get(path)
        if item is None: return None
        doc = item.get('doc')
        try: stat = os.stat(path); file_version = (stat.st_mtime_ns, stat.st_size)
        except OSError:return None
        state=(id(item),id(doc),file_version,item.get('page'),item.get('rotation_dirty'),
               repr(item.get('positions',{})),bool(getattr(doc,'is_dirty',False)),
               item.get('_plugin_generation', 0))
        token=hashlib.sha256(repr(state).encode('utf-8')).hexdigest()
        return {'path':path, 'name':item.get('display_name', os.path.basename(path)),
                'token':token, 'type':os.path.splitext(path)[1].lower()}

    def list_open_documents(self):
        """Return metadata for open PDF/Office documents, without reading content."""
        if self.closed:
            raise RuntimeError('外掛已關閉')
        selected = self.app.tabs.select()
        result = []
        for path, item in (*self.app.files.items(), *self.app.office_files.items()):
            info = self._document_info(path)
            if info is not None and item.get('tab') is not None:
                info['selected'] = str(item['tab']) == selected
                result.append(info)
        return result

    def select_open_document(self, path, expected_token):
        """Select a previously listed document after checking its state token."""
        if self.closed:
            raise RuntimeError('外掛已關閉')
        if not isinstance(path, str) or not isinstance(expected_token, str) or not expected_token:
            raise ValueError('請提供已開啟文件的路徑及版本。')
        if getattr(self.app, '_pdf_editor', None) is not None:
            raise RuntimeError('請先套用或關閉 PDF 編輯模式。')
        info = self._document_info(path)
        item = self.app.files.get(path) or self.app.office_files.get(path)
        if not info or not item or info['token'] != expected_token or item.get('tab') is None:
            raise RuntimeError('文件已關閉或變更，請重新選擇。')
        self.app.tabs.select(item['tab'])
        self.app.on_tab()
        return self.current_document()

    def document_is_current(self, token):
        current = self.current_document()
        return bool(current and current['token'] == token)

    def notify_document_changed(self):
        """Cancel stale jobs immediately and notify subscribers when identity changes."""
        if self.closed:
            return
        current = self.current_document()
        token = current['token'] if current else None
        for cancel, expected, *_ in tuple(self._jobs.values()):
            if expected and expected != token:
                cancel.set()
        if token != self._last_document_notice:
            self._last_document_notice = token
            self.emit('document_changed', current)

    def _check_selected_document(self, path):
        tabs = getattr(self.app, 'tabs', None)
        if tabs is None: return
        selected = tabs.select()
        for opened, item in (*self.app.files.items(), *self.app.office_files.items()):
            if (str(item.get('tab')) == selected and
                    os.path.normcase(os.path.abspath(opened)) != os.path.normcase(os.path.abspath(path))):
                raise RuntimeError('目前選取的文件已變更，請重新執行。')

    def read_pdf_snapshot(self, expected_revision=None, expected_document_token=None):
        """Return a bounded, serialized PDF working snapshot on the UI thread.

        The revision hashes a serialized in-memory snapshot, not the original
        file bytes or a signature validation result. No page or document object
        escapes to the caller.
        """
        if self.closed:
            raise RuntimeError('外掛已關閉')
        current = self.current_document()
        if not current or current['type'] != '.pdf':
            raise RuntimeError('請先選取已開啟的 PDF 文件。')
        if expected_document_token is not None and current['token'] != expected_document_token:
            raise RuntimeError('目前文件或頁面已變更，請重新選擇。')
        self._check_selected_document(current['path'])
        return self._read_open_pdf_snapshot(current, expected_revision)

    def _read_open_pdf_snapshot(self, current, expected_revision=None):
        if getattr(self.app, '_pdf_editor', None) is not None:
            raise RuntimeError('請先套用或關閉 PDF 編輯模式，再讀取文件。')
        item = self.app.files.get(current['path'])
        if not item or any(item.get('positions', {}).values()):
            raise RuntimeError('文件有尚未套用的簽名，請先保存或移除。')
        doc = item.get('doc')
        if doc is None or getattr(doc, 'is_closed', False):
            raise RuntimeError('PDF 文件已關閉。')
        index = item.get('page', 0)
        if type(index) is not int or index < 0 or index >= len(doc):
            raise ValueError('目前頁碼超出範圍。')
        if os.stat(current['path']).st_size > 64 * 1024 * 1024:
            raise ValueError('來源 PDF 超過 64 MiB 限制。')
        raw = doc.tobytes(garbage=0, deflate=False, no_new_id=True)
        if len(raw) > 64 * 1024 * 1024:
            raise ValueError('PDF 快照超過 64 MiB 限制。')
        revision = hashlib.sha256(raw).hexdigest()
        if expected_revision is not None and expected_revision != revision:
            raise RuntimeError('PDF 內容已變更，請重新讀取。')
        return {'document':current, 'revision':revision, 'page':index,
                'page_count':len(doc), 'pdf_bytes':raw}

    def read_open_pdf_snapshots(self, documents):
        """Snapshot explicitly selected open PDFs on the UI thread without changing tabs."""
        if self.closed:
            raise RuntimeError('外掛已關閉')
        if (not isinstance(documents, (list, tuple)) or not 1 <= len(documents) <= 10 or
                any(not isinstance(item, dict) or not isinstance(item.get('path'), str) or
                    not isinstance(item.get('token'), str) or not item['token'] for item in documents)):
            raise ValueError('請提供一至十份已開啟文件的路徑與 token。')
        paths = [item['path'] for item in documents]
        if len(set(paths)) != len(paths):
            raise ValueError('文件不可重複。')
        checked = []
        for requested in documents:
            current = self._document_info(requested['path'])
            if (not current or current['type'] != '.pdf' or
                    current['path'] not in self.app.files or current['token'] != requested['token']):
                raise RuntimeError('文件已關閉或變更，請重新選擇。')
            checked.append(current)
        snapshots = []
        total = 0
        for current in checked:
            snapshot = self._read_open_pdf_snapshot(current)
            total += len(snapshot['pdf_bytes'])
            if total > 64 * 1024 * 1024:
                raise ValueError('所有 PDF 快照合計超過 64 MiB 限制。')
            snapshots.append(snapshot)
        for current in checked:
            latest = self._document_info(current['path'])
            if not latest or latest['token'] != current['token']:
                raise RuntimeError('讀取期間文件已變更，請重新選擇。')
        return snapshots

    def read_pdf_page(self, page=None, expected_revision=None, expected_document_token=None):
        """Read one page of text from an immutable PDF working snapshot."""
        import pymupdf
        data = self.read_pdf_snapshot(expected_revision, expected_document_token)
        index = data['page'] if page is None else page
        if type(index) is not int or index < 0 or index >= data['page_count']:
            raise ValueError('頁碼超出範圍；頁碼從 0 開始。')
        raw = data.pop('pdf_bytes')
        with pymupdf.open(stream=raw, filetype='pdf') as snapshot:
            text = snapshot[index].get_text('text')
            if len(text) > 1000000:
                raise ValueError('頁面文字超過長度限制。')
            data.update(page=index, text=text)
            return data

    def read_original_pdf(self, expected_document_token=None, expected_sha256=None):
        """Read exact disk bytes only when they match the visible clean PDF.

        Does not certify signer identity, trust or revocation. An unrelated
        process can still modify the disk file after this method returns.
        """
        import pymupdf
        working = self.read_pdf_snapshot(expected_document_token=expected_document_token)
        current = working['document']
        item = self.app.files[current['path']]
        doc = item['doc']
        if (doc.is_dirty or item.get('rotation_dirty') or item.get('unsigned_edit_document')
                or getattr(doc, 'is_repaired', False)):
            raise RuntimeError('文件有未保存的修改或為編輯工作稿；請先保存並重新開啟檔案。')
        path = current['path']
        def identity(stat):
            return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns
        before = os.stat(path)
        if before.st_size <= 0 or before.st_size > 64 * 1024 * 1024:
            raise ValueError('來源 PDF 大小無效或超過 64 MiB。')
        with open(path, 'rb') as stream:
            if identity(os.fstat(stream.fileno())) != identity(before):
                raise RuntimeError('來源檔案已變更，請重新開啟。')
            raw = stream.read(64 * 1024 * 1024 + 1)
            after_handle = os.fstat(stream.fileno())
        if (len(raw) != before.st_size or len(raw) > 64 * 1024 * 1024 or
                identity(after_handle) != identity(before) or identity(os.stat(path)) != identity(before)):
            raise RuntimeError('讀取期間來源檔案已變更，請重新開啟。')
        digest = hashlib.sha256(raw).hexdigest()
        if expected_sha256 is not None and digest != expected_sha256:
            raise RuntimeError('來源檔案雜湊已變更，請重新確認。')
        try:
            with pymupdf.open(stream=raw, filetype='pdf') as check:
                if check.needs_pass or len(check) < 1 or check.is_repaired:
                    raise ValueError('來源 PDF 已加密、沒有頁面或需要修復。')
                serialized = check.tobytes(garbage=0, deflate=False, no_new_id=True)
        except (pymupdf.FileDataError, pymupdf.EmptyFileError) as exc:
            raise ValueError('來源 PDF 無法讀取。') from exc
        if hashlib.sha256(serialized).hexdigest() != working['revision']:
            raise RuntimeError('磁碟文件與目前畫面不一致，請重新開啟。')
        self.read_pdf_snapshot(expected_document_token=current['token'], expected_revision=working['revision'])
        if identity(os.stat(path)) != identity(before):
            raise RuntimeError('來源檔案已變更，請重新開啟。')
        return {'document':current, 'sha256':digest, 'page_count':working['page_count'],
                'pdf_bytes':raw, 'working_revision':working['revision']}

    def read_original_office(self, expected_document_token=None, expected_sha256=None):
        """Read exact OOXML disk bytes, not unsaved changes in Office apps."""
        if self.closed: raise RuntimeError('外掛已關閉')
        current = self.current_document()
        required = {'.docx':'word/document.xml', '.xlsx':'xl/workbook.xml', '.pptx':'ppt/presentation.xml'}
        if not current or current['type'] not in required or current['path'] not in self.app.office_files:
            raise RuntimeError('請先選取已開啟的 Office 文件分頁。')
        if expected_document_token is not None and current['token'] != expected_document_token:
            raise RuntimeError('目前文件已變更，請重新選擇。')
        self._check_selected_document(current['path'])
        if getattr(self.app, '_pdf_editor', None) is not None:
            raise RuntimeError('請先套用或關閉 PDF 編輯模式。')
        path=current['path']
        def identity(stat): return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns
        before=os.stat(path)
        if before.st_size <= 0 or before.st_size > 64 * 1024 * 1024:
            raise ValueError('Office 檔案大小無效或超過 64 MiB。')
        with open(path,'rb') as stream:
            if identity(os.fstat(stream.fileno())) != identity(before):
                raise RuntimeError('來源檔案已變更，請重新開啟。')
            raw=stream.read(64 * 1024 * 1024 + 1)
            after_handle=os.fstat(stream.fileno())
        if (len(raw) != before.st_size or len(raw) > 64 * 1024 * 1024 or
                identity(after_handle) != identity(before) or identity(os.stat(path)) != identity(before)):
            raise RuntimeError('讀取期間來源檔案已變更，請重新開啟。')
        digest=hashlib.sha256(raw).hexdigest()
        if expected_sha256 is not None and digest != expected_sha256:
            raise RuntimeError('來源檔案雜湊已變更，請重新確認。')
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as package:
                entries=package.infolist()
                if len(entries) > 20000 or any(entry.flag_bits & 1 for entry in entries):
                    raise ValueError('Office 文件項目過多或含加密項目。')
                names=[entry.filename for entry in entries]
                for name in ('[Content_Types].xml','_rels/.rels',required[current['type']]):
                    if names.count(name) != 1:
                        raise ValueError('Office 文件缺少必要項目或包含重複項目。')
        except zipfile.BadZipFile as exc:
            raise ValueError('Office 檔案不是可讀取的 OOXML 封裝。') from exc
        if not self.document_is_current(current['token']) or identity(os.stat(path)) != identity(before):
            raise RuntimeError('來源文件已變更，請重新確認。')
        self._check_selected_document(path)
        return {'document':current, 'sha256':digest, 'office_bytes':raw, 'disk_only':True}

    def theme(self):
        from quick_sign import THEME_PALETTES
        return dict(THEME_PALETTES.get(self.app.theme_choice.get(), THEME_PALETTES['清爽藍']))

    def set_status(self, text):
        if not self.closed: self.app.status.config(text=str(text)[:500])

    def open_document(self, path):
        if self.closed: return False
        return self.app.open_document(os.fspath(path))

    def open_pdf_result(self, path, source_token, source_revision):
        """Open a distinct PDF result only while its source snapshot is current.

        This validates and opens an already-created file; it does not write,
        rename, verify a signature, or sandbox the calling plugin.
        """
        if not isinstance(source_token, str) or not isinstance(source_revision, str):
            raise ValueError('必須提供來源文件與內容版本。')
        source = self.read_pdf_snapshot(expected_document_token=source_token,
                                        expected_revision=source_revision)['document']['path']
        result, before = self._validate_pdf_result(path, [source])
        self.read_pdf_snapshot(expected_document_token=source_token, expected_revision=source_revision)
        self._check_result_identity(result, before)
        return self.app.open_document(result)

    def open_pdf_bytes_result(self, data, source_token, source_revision):
        """Open a validated unsigned PDF byte result as an unsaved working copy."""
        if not isinstance(source_token, str) or not isinstance(source_revision, str):
            raise ValueError('請提供有效的 PDF 位元組與來源版本。')
        def verify():
            return self.read_pdf_snapshot(expected_document_token=source_token,
                                          expected_revision=source_revision)['document']['path']
        return self._open_unsigned_pdf_bytes(data, verify)

    def open_pdf_bytes_result_for_sources(self, data, sources, active_token):
        """Open unsigned bytes only while all declared source snapshots match."""
        def verify():
            checked = self._verify_pdf_result_sources(sources, active_token)
            return checked[0]['path']
        return self._open_unsigned_pdf_bytes(data, verify)

    def _open_unsigned_pdf_bytes(self, data, verify):
        import pymupdf
        if self.closed:
            raise RuntimeError('外掛已關閉')
        if (not isinstance(data, bytes) or not data.startswith(b'%PDF-') or
                not 0 < len(data) <= 64 * 1024 * 1024):
            raise ValueError('請提供有效的 PDF 位元組與來源版本。')
        source = verify()
        try:
            with pymupdf.open(stream=data, filetype='pdf') as doc:
                if doc.needs_pass or len(doc) < 1 or doc.is_repaired or doc.get_sigflags() > 0:
                    raise ValueError('結果 PDF 已加密、損壞或包含簽章欄位，無法作為未簽署工作稿。')
        except (pymupdf.FileDataError, pymupdf.EmptyFileError) as exc:
            raise ValueError('結果 PDF 無法讀取。') from exc
        cache = self.app.editor_cache.name
        fd, path = tempfile.mkstemp(prefix='plugin_result_', suffix='.pdf', dir=cache)
        opened = False
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(data); stream.flush(); os.fsync(stream.fileno())
            from pdf_editor_core import assert_unsigned
            from signoff_v2 import has_v2_evidence
            from parallel_merge import is_parallel
            assert_unsigned(path)
            if has_v2_evidence(path) or is_parallel(path):
                raise ValueError('結果含簽署證據，不能作為未簽署工作稿。')
            with open(path, 'rb') as stream:
                copied = stream.read(64 * 1024 * 1024 + 1)
                if len(copied) != len(data) or hashlib.sha256(copied).digest() != hashlib.sha256(data).digest():
                    raise RuntimeError('結果工作稿在驗證期間變更。')
            verify()
            if not self.app.open_document(path):
                raise RuntimeError('無法開啟外掛結果。')
            opened = True
            item = self.app.files[path]
            source_item = self.app.files[source]
            origin = source_item.get('origin_path') or source
            base = os.path.splitext(os.path.basename(source_item.get('display_name') or source))[0]
            suggested = base + '_外掛結果.pdf'
            item.update(unsigned_edit_document=True, saved=False, signature_status='edited',
                        origin_path=origin, suggested_save_name=suggested, display_name=suggested)
            self.app.tabs.tab(item['tab'], text=self.app._tab_caption(suggested, 'edited'))
            return {'path':path, 'sha256':hashlib.sha256(data).hexdigest()}
        finally:
            if not opened:
                try: os.unlink(path)
                except OSError: pass

    def _validate_pdf_result(self, path, sources):
        import pymupdf
        result = os.path.abspath(os.fspath(path))
        if not result.lower().endswith('.pdf') or os.path.islink(result) or not os.path.isfile(result):
            raise ValueError('結果必須是可讀取、非符號連結的 PDF 檔案。')
        for opened in [*sources, *self.app.files.keys(), *self.app.office_files.keys()]:
            try:
                if os.path.samefile(result, opened):
                    raise ValueError('結果必須是未開啟的新檔案，不可使用來源或其他已開啟文件。')
            except FileNotFoundError:
                continue
        stat_before = os.stat(result)
        if stat_before.st_size <= 0 or stat_before.st_size > 64 * 1024 * 1024:
            raise ValueError('結果 PDF 大小無效或超過 64 MiB。')
        with open(result, 'rb') as stream:
            if not stream.read(8).startswith(b'%PDF-'):
                raise ValueError('結果不是有效的 PDF 檔案。')
        try:
            with pymupdf.open(result) as doc:
                if doc.needs_pass or len(doc) < 1 or doc.is_repaired:
                    raise ValueError('結果 PDF 已加密、沒有頁面或需要修復。')
        except (pymupdf.FileDataError, pymupdf.EmptyFileError) as exc:
            raise ValueError('結果 PDF 無法讀取。') from exc
        self._check_result_identity(result, stat_before)
        return result, stat_before

    @staticmethod
    def _check_result_identity(result, stat_before):
        stat_after = os.stat(result)
        if (stat_before.st_dev, stat_before.st_ino, stat_before.st_size, stat_before.st_mtime_ns) != (
                stat_after.st_dev, stat_after.st_ino, stat_after.st_size, stat_after.st_mtime_ns):
            raise RuntimeError('結果文件在驗證期間已變更，請重新執行。')

    def open_pdf_result_for_sources(self, path, sources, active_token):
        """Open a result only if every explicit PDF source still matches its snapshot."""
        required = self._verify_pdf_result_sources(sources, active_token)
        result, before = self._validate_pdf_result(path, [item['path'] for item in required])
        self._verify_pdf_result_sources(sources, active_token)
        self._check_result_identity(result, before)
        return self.app.open_document(result)

    def _verify_pdf_result_sources(self, sources, active_token):
        if self.closed:
            raise RuntimeError('外掛已關閉')
        if (not isinstance(active_token, str) or not active_token or
                not isinstance(sources, (list, tuple)) or not 1 <= len(sources) <= 10):
            raise ValueError('請提供目前文件 token 與一至十份 PDF 來源。')
        required = []
        for source in sources:
            if (not isinstance(source, dict) or not isinstance(source.get('path'), str) or
                    not isinstance(source.get('token'), str) or not source['token'] or
                    not isinstance(source.get('revision'), str) or
                    not re.fullmatch(r'[0-9a-f]{64}', source['revision'])):
                raise ValueError('PDF 來源必須包含路徑、token 與快照版本。')
            required.append(source)
        if len({entry['path'] for entry in required}) != len(required):
            raise ValueError('PDF 來源不可重複。')
        current = self.current_document()
        if not current or current['token'] != active_token:
            raise RuntimeError('目前文件已變更，請重新執行。')
        self._check_selected_document(current['path'])
        total = 0
        for expected in required:
            info = self._document_info(expected['path'])
            if not info or info['path'] not in self.app.files or info['token'] != expected['token']:
                raise RuntimeError('來源文件已關閉或變更，請重新執行。')
            snapshot = self._read_open_pdf_snapshot(info, expected_revision=expected['revision'])
            total += len(snapshot['pdf_bytes'])
            if total > 64 * 1024 * 1024:
                raise ValueError('來源 PDF 快照合計超過 64 MiB 限制。')
        return required

    def save_current_document(self):
        current = self.current_document()
        if not current or self.app.active != current['path']:
            raise RuntimeError('請先切換到要儲存的 PDF 文件分頁。')
        return self.app.save_current()

    def invoke_tool(self, action):
        actions = {'ocr':lambda:self.app.open_document_tool('ocr'),
                   'chat':lambda:self.app.open_document_tool('chat'),
                   'translate':self.app._show_translation_menu,
                   'pages':self.app.open_page_transfer,
                   'signature_inventory':self.app.open_signature_explorer,
                   'audit_evidence':self.app.inspect_audit_evidence,
                   'parallel_signoffs':self.app.merge_parallel_signoffs}
        if self.closed or action not in actions: raise ValueError('不支援的文件工具')
        return actions[action]()

    def ask_ai(self, messages, cancel_event=None):
        """Synchronous AI request; call inside run_background after user action."""
        from document_workspace import Workspace, _validate_url, _json
        if self.closed or (cancel_event and cancel_event.is_set()):raise RuntimeError('工作已取消')
        if not isinstance(messages,list) or not 1<=len(messages)<=40:
            raise ValueError('AI 訊息格式無效')
        if any(not isinstance(m,dict) or m.get('role') not in ('system','user','assistant')
               or not isinstance(m.get('content'),str) for m in messages):
            raise ValueError('AI 訊息格式無效')
        if sum(len(m['content']) for m in messages)>60000:raise ValueError('AI 訊息超過長度限制')
        workspace=Workspace()
        try:
            base=_validate_url(workspace.settings['ai_url'])
            if not base:raise ValueError('請先在設定中指定 AI API 位址')
            url=base if base.endswith('/chat/completions') else base.rstrip('/')+'/chat/completions'
            result=_json('POST',url,{'model':workspace.settings['ai_model'],'messages':messages,
                'temperature':.2,'stream':False},timeout=110,
                headers={'Authorization':'Bearer '+os.environ.get('PDFQUICKSIGN_AI_API_KEY','local')})
            if self.closed or (cancel_event and cancel_event.is_set()):raise RuntimeError('工作已取消')
            try:answer=result['choices'][0]['message']['content']
            except (KeyError,IndexError,TypeError) as exc:raise ValueError('AI 回應格式異常') from exc
            if not isinstance(answer,str) or not answer.strip():raise ValueError('AI 回傳空內容')
            return answer
        finally:workspace.close()

    def settings_path(self):
        root = Path(os.environ.get('LOCALAPPDATA') or (Path.home()/'.local'/'share'))
        return root/'PDFQuickSign'/'plugin_settings'/(self.plugin_id+'.json')

    def _secret_target(self, name):
        if self.closed: raise RuntimeError('外掛已關閉')
        valid = r'[a-z][a-z0-9_-]{0,47}'
        if (not isinstance(self.plugin_id, str) or not re.fullmatch(valid, self.plugin_id) or
                not isinstance(name, str) or not re.fullmatch(valid, name)):
            raise ValueError('機密名稱或外掛 ID 無效')
        if os.name != 'nt': raise RuntimeError('機密保存目前僅支援 Windows 認證管理員。')
        return 'PDFQuickSign/plugin/' + self.plugin_id + '/' + name

    def set_secret(self, name, value):
        """Store a secret under this plugin ID in Windows Credential Manager."""
        target = self._secret_target(name)
        import win32cred
        import pywintypes
        if (not isinstance(value, str) or not value or '\0' in value or
                len(value.encode('utf-16-le')) > 2048):
            raise ValueError('機密不得為空或包含空字元，且不可超過 2048 位元組。')
        try:
            win32cred.CredWrite({'Type':win32cred.CRED_TYPE_GENERIC, 'TargetName':target,
                'CredentialBlob':value, 'Persist':win32cred.CRED_PERSIST_LOCAL_MACHINE,
                'UserName':'PDFQuickSign'}, 0)
        except pywintypes.error as exc:
            raise RuntimeError(f'Windows 認證管理員寫入失敗（錯誤碼 {exc.winerror}）。') from None

    def get_secret(self, name):
        target = self._secret_target(name)
        import win32cred
        import pywintypes
        try:
            credential = win32cred.CredRead(target, win32cred.CRED_TYPE_GENERIC, 0)
        except pywintypes.error as exc:
            if exc.winerror == 1168: return None
            raise RuntimeError(f'Windows 認證管理員讀取失敗（錯誤碼 {exc.winerror}）。') from None
        try:
            return bytes(credential['CredentialBlob']).decode('utf-16-le')
        except (UnicodeError, KeyError, TypeError, ValueError):
            raise RuntimeError('Windows 認證管理員中的機密格式無效。') from None

    def delete_secret(self, name):
        target = self._secret_target(name)
        import win32cred
        import pywintypes
        try:
            win32cred.CredDelete(target, win32cred.CRED_TYPE_GENERIC, 0)
            return True
        except pywintypes.error as exc:
            if exc.winerror == 1168: return False
            raise RuntimeError(f'Windows 認證管理員刪除失敗（錯誤碼 {exc.winerror}）。') from None

    def read_settings(self):
        try:
            path=self.settings_path()
            if path.stat().st_size > 1024*1024: raise ValueError('外掛設定超過大小限制')
            value=json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(value, dict): raise ValueError('外掛設定必須是 JSON 物件')
            return value
        except FileNotFoundError: return {}

    @contextmanager
    def _settings_lock(self):
        path = self.settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with _SETTINGS_LOCKS_GUARD:
            local_lock = _SETTINGS_LOCKS.setdefault(str(path), threading.RLock())
        with local_lock:
            lock_path = path.with_suffix('.lock')
            with open(lock_path, 'a+b') as stream:
                stream.seek(0, os.SEEK_END)
                if stream.tell() == 0:
                    stream.write(b'\0'); stream.flush()
                deadline = time.monotonic() + 3
                while True:
                    try:
                        stream.seek(0)
                        if os.name == 'nt':
                            import msvcrt
                            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                        else:
                            import fcntl
                            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except (OSError, BlockingIOError):
                        if time.monotonic() >= deadline:
                            raise TimeoutError('外掛設定正在被其他程序使用，請稍後再試。')
                        time.sleep(.05)
                try:
                    yield
                finally:
                    stream.seek(0)
                    if os.name == 'nt':
                        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def write_settings(self, values):
        if self.closed: raise RuntimeError('外掛已關閉')
        if not isinstance(values, dict): raise ValueError('外掛設定必須是 JSON 物件')
        with self._settings_lock():
            self._write_settings_unlocked(values)

    def update_settings(self, changes, baseline=None):
        """Merge keys atomically among cooperating host processes.

        baseline maps keys to (present, value) as originally shown to a user.
        """
        if self.closed: raise RuntimeError('外掛已關閉')
        if not isinstance(changes, dict): raise ValueError('外掛設定必須是 JSON 物件')
        with self._settings_lock():
            current = self.read_settings()
            if baseline is not None:
                for key, (present, previous) in baseline.items():
                    value = current.get(key)
                    if ((key in current) != present or
                            (present and (type(value) is not type(previous) or value != previous))):
                        raise ValueError('外掛設定已被其他程序變更，請放棄草稿並重新載入。')
            current.update(changes)
            self._write_settings_unlocked(current)
            return current

    def _write_settings_unlocked(self, values):
        data=json.dumps(values,ensure_ascii=False,indent=2).encode('utf-8')
        if len(data)>1024*1024: raise ValueError('外掛設定超過大小限制')
        path=self.settings_path();path.parent.mkdir(parents=True,exist_ok=True)
        fd,temp=tempfile.mkstemp(prefix='.settings-',dir=path.parent)
        try:
            with os.fdopen(fd,'wb') as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
            os.replace(temp,path)
        finally:
            if os.path.exists(temp):os.unlink(temp)

    def subscribe(self, event, callback):
        if event not in ('document_changed','theme_changed','invocation_context_changed') or not callable(callback):
            raise ValueError('不支援的事件')
        subscription=(event,callback)
        self._subscriptions.append(subscription)
        def unsubscribe():
            if subscription in self._subscriptions:self._subscriptions.remove(subscription)
        return unsubscribe

    def emit(self, event, payload):
        if self.closed:return
        for name, callback in tuple(self._subscriptions):
            if name == event:
                try:callback(payload)
                except Exception:logging.exception('Plugin event callback failed: %s',self.plugin_id)

    def _service_registry(self):
        if self.closed or self.app is None:
            raise RuntimeError('外掛服務已關閉')
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError('外掛服務必須在主執行緒操作。')
        if not hasattr(self.app, '_plugin_service_registry'):
            self.app._plugin_service_registry = {}
        return self.app._plugin_service_registry

    def register_service(self, name, handler):
        """Register a synchronous local service for this instance's lifetime."""
        return self._register_service(name, handler, asynchronous=False)

    def _notify_registry_changed(self):
        callback = getattr(self.app, '_update_plugin_toolbar_availability', None)
        root = getattr(self.app, 'root', None)
        if callable(callback) and root is not None and threading.current_thread() is threading.main_thread():
            try: root.after_idle(callback)
            except Exception: pass

    def register_async_service(self, name, handler, accept_binary=False):
        """Register handler(operation, object, cancel_event) for worker execution."""
        if type(accept_binary) is not bool:
            raise ValueError('外掛服務附件設定無效。')
        return self._register_service(name, handler, asynchronous=True, accept_binary=accept_binary)

    def _register_service(self, name, handler, asynchronous, accept_binary=False):
        registry = self._service_registry()
        if (not isinstance(name, str) or len(name) > 120 or
                not re.fullmatch(r'[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+', name) or
                not callable(handler)):
            raise ValueError('外掛服務名稱或處理函式無效。')
        if name in registry:
            raise ValueError('此外掛服務名稱已註冊。')
        entry = {'owner':self, 'handler':handler, 'busy':False, 'asynchronous':asynchronous,
                 'accept_binary':accept_binary}
        registry[name] = entry
        self._provided_services.add(name)
        self._notify_registry_changed()
        def remove():
            with self._service_calls_lock:
                if any(call['entry'] is entry for call in self._service_calls.values()):
                    raise RuntimeError('外掛服務仍有背景工作，請先取消並等候完成。')
            if registry.get(name) is entry:
                registry.pop(name)
                self._notify_registry_changed()
            self._provided_services.discard(name)
        return remove

    def list_services(self):
        registry = self._service_registry()
        return [{'name':name, 'provider':entry['owner'].plugin_id}
                for name, entry in sorted(registry.items())]

    def describe_service(self, name):
        registry = self._service_registry()
        entry = registry.get(name) if isinstance(name, str) else None
        if not entry or entry['owner'].closed:
            return None
        return {'name':name, 'provider':entry['owner'].plugin_id,
                'asynchronous':entry['asynchronous'], 'accept_binary':entry['accept_binary']}

    def invoke_service(self, name, operation, payload):
        """Call a live provider synchronously with bounded JSON object copies."""
        registry = self._service_registry()
        if (not isinstance(name, str) or not isinstance(operation, str) or
                not re.fullmatch(r'[a-z][a-z0-9_]{0,47}', operation) or not isinstance(payload, dict)):
            raise ValueError('外掛服務呼叫參數無效。')
        entry = registry.get(name)
        if not entry or entry['owner'].closed:
            raise RuntimeError('所需外掛服務目前未啟用。')
        if entry['asynchronous']:
            raise ValueError('此服務必須使用非同步呼叫。')
        if entry['busy']:
            raise RuntimeError('此外掛服務正在處理另一個呼叫。')
        request = _copy_service_object(payload)
        entry['busy'] = True
        try:
            try:
                response = entry['handler'](operation, request)
            except Exception:
                raise RuntimeError('外掛服務執行失敗；請檢查提供者狀態。') from None
            if registry.get(name) is not entry or entry['owner'].closed:
                raise RuntimeError('外掛服務已關閉，結果已忽略。')
            return _copy_service_object(response)
        finally:
            entry['busy'] = False

    def invoke_service_async(self, name, operation, payload, on_success, on_error,
                             document_token=None, on_progress=None, on_cancelled=None, *, attachments=None):
        registry = self._service_registry()
        if (not isinstance(name, str) or not isinstance(operation, str) or
                not re.fullmatch(r'[a-z][a-z0-9_]{0,47}', operation) or not isinstance(payload, dict)):
            raise ValueError('外掛服務呼叫參數無效。')
        entry = registry.get(name)
        if not entry or entry['owner'].closed:
            raise RuntimeError('所需外掛服務目前未啟用。')
        if not entry['asynchronous']:
            raise ValueError('此服務僅支援同步呼叫。')
        request = _copy_service_object(payload)
        if document_token is not None:
            current = self.current_document()
            if not current or current['token'] != document_token:
                raise RuntimeError('目前文件已變更，請重新選擇。')
            self._check_selected_document(current['path'])
        if attachments is None:
            attachments = {}
        if (not isinstance(attachments, dict) or len(attachments) > 5 or
                any(not isinstance(key, str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,31}', key)
                    or not isinstance(value, bytes) for key, value in attachments.items())):
            raise ValueError('服務附件必須是最多五組名稱及不可變位元組。')
        if attachments and not entry['accept_binary']:
            raise ValueError('此服務不接受二進位附件。')
        binary = dict(attachments)
        binary_size = sum(len(value) for value in binary.values())
        if binary_size > 64 * 1024 * 1024:
            raise ValueError('服務附件合計超過 64 MiB。')
        if not hasattr(self.app, '_plugin_binary_budget'):
            self.app._plugin_binary_budget = {'lock':threading.Lock(), 'used':0}
        budget = self.app._plugin_binary_budget
        with budget['lock']:
            if budget['used'] + binary_size > 128 * 1024 * 1024:
                raise RuntimeError('外掛背景附件記憶體額度不足，請等候其他工作完成。')
            budget['used'] += binary_size
        released = False
        def release_budget():
            nonlocal released
            with budget['lock']:
                if not released:
                    budget['used'] -= binary_size
                    released = True
        owner = entry['owner']
        call_id = uuid.uuid4().hex
        call = {'entry':entry, 'cancel':None, 'requested':False}
        with owner._service_calls_lock:
            if len(owner._service_calls) >= 16:
                release_budget()
                raise RuntimeError('外掛服務背景工作已達數量上限。')
            owner._service_calls[call_id] = call
        def work(cancel):
            try:
                with owner._service_calls_lock:
                    call['cancel'] = cancel
                    if call['requested'] or owner.closed:
                        cancel.set()
                if cancel.is_set(): return {}
                try:
                    if entry['accept_binary']:
                        result = entry['handler'](operation, request, cancel, binary)
                    else:
                        result = entry['handler'](operation, request, cancel)
                except Exception:
                    raise RuntimeError('外掛服務執行失敗；請檢查提供者狀態。') from None
                if cancel.is_set() or owner.closed: return {}
                return _copy_service_object(result)
            finally:
                with owner._service_calls_lock:
                    owner._service_calls.pop(call_id, None)
                release_budget()
        try:
            return self.run_background(work, on_success, on_error, document_token,
                                       on_progress, on_cancelled)
        except BaseException:
            with owner._service_calls_lock:
                owner._service_calls.pop(call_id, None)
            release_budget()
            raise

    def has_service_calls(self):
        with self._service_calls_lock:
            return bool(self._service_calls)

    def cancel_service_calls(self):
        with self._service_calls_lock:
            for call in self._service_calls.values():
                call['requested'] = True
                if call['cancel'] is not None:
                    call['cancel'].set()

    def register_command(self, label, callback, icon_name=None, help_text=''):
        if self.closed or not callable(callback) or not str(label).strip():
            raise ValueError('外掛命令無效')
        from tkinter import ttk
        if icon_name:
            button=self.app._icon_button(self.app._toolbar_groups['文件'], str(icon_name), callback,
                                         help_text or str(label), label=str(label)[:24])
        else:
            button=ttk.Button(self.app._toolbar_groups['文件'], text=str(label)[:24], command=callback)
            button.pack(side='left',padx=2)
        self._commands.append(button)
        def remove():
            if button in self._commands:self._commands.remove(button)
            if button.winfo_exists():button.destroy()
        return remove

    def register_settings(self, title, build):
        if self.closed or not str(title).strip() or not callable(build):
            raise ValueError('外掛設定註冊無效')
        from tkinter import ttk
        panel=ttk.LabelFrame(self.app._settings_pages['外掛'],text=str(title)[:40],padding=6)
        panel.pack(fill='x',padx=6,pady=4)
        try:build(panel)
        except Exception:
            panel.destroy();raise
        self._setting_panels.append(panel)
        def remove():
            if panel in self._setting_panels:self._setting_panels.remove(panel)
            if panel.winfo_exists():panel.destroy()
        return remove

    def run_background(self, work, on_success, on_error, document_token=None, on_progress=None, on_cancelled=None):
        """Worker receives a cancellation Event; UI callbacks run on Tk thread."""
        if self.closed or not all(callable(v) for v in (work,on_success,on_error)):
            raise ValueError('背景工作參數無效')
        job_id=uuid.uuid4().hex;cancel=threading.Event()
        if on_progress is not None and not callable(on_progress):raise ValueError('進度回呼無效')
        if on_cancelled is not None and not callable(on_cancelled):raise ValueError('取消回呼無效')
        with _ACTIVE_WORKERS_GUARD:
            active = _ACTIVE_WORKERS.setdefault(self.plugin_id, {})
            if any(event.is_set() for event in active.values()):
                raise RuntimeError('此外掛先前的取消工作尚未結束，請稍候。')
            active[job_id] = cancel
        self._jobs[job_id]=(cancel,document_token,on_success,on_error,on_progress,on_cancelled)
        def report(value):
            # At most one queue marker per job; retain only its latest value.
            # Never touch Tk or the host's job dictionary from a worker thread.
            with self._progress_lock:
                if self.closed or cancel.is_set(): return
                if job_id not in self._pending_progress:
                    self._queue.put((job_id, 'progress', None))
                self._pending_progress[job_id] = value
        cancel.report = report
        def run():
            try:
                try: result=work(cancel)
                except BaseException as exc: kind, result = 'error', exc
                else: kind = 'success'
            finally:
                with _ACTIVE_WORKERS_GUARD:
                    active = _ACTIVE_WORKERS.get(self.plugin_id, {})
                    active.pop(job_id, None)
                    if not active: _ACTIVE_WORKERS.pop(self.plugin_id, None)
            self._queue.put((job_id,kind,result))
        scheduled_here = False
        try:
            if self._poll_id is None:
                self._poll_id=self.app.root.after(40,self._poll)
                scheduled_here = True
            threading.Thread(target=run,daemon=True,name='PDFQS-plugin-'+self.plugin_id).start()
        except Exception:
            self._jobs.pop(job_id, None)
            if scheduled_here and not self._jobs:
                try: self.app.root.after_cancel(self._poll_id)
                except Exception: pass
                self._poll_id = None
            with _ACTIVE_WORKERS_GUARD:
                active = _ACTIVE_WORKERS.get(self.plugin_id, {})
                active.pop(job_id, None)
                if not active: _ACTIVE_WORKERS.pop(self.plugin_id, None)
            raise
        self._update_command_availability()
        return job_id

    def _update_command_availability(self):
        """Refresh host controls from the Tk thread after job state changes."""
        update = getattr(self.app, '_update_plugin_toolbar_availability', None)
        if callable(update):
            try: update()
            except Exception: logging.exception('Could not update plugin command availability')

    def cancel_job(self, job_id):
        job=self._jobs.get(job_id)
        if job:job[0].set()
        return bool(job)

    @staticmethod
    def _display_progress(value):
        """Extract only bounded numeric progress; never expose plugin text."""
        if not isinstance(value, dict): return None
        percent = value.get('percent')
        if type(percent) in (int, float) and 0 <= percent <= 100 and math.isfinite(percent):
            return f'{percent:.0f}%'
        current, total = value.get('index'), value.get('total')
        if type(current) is int and type(total) is int and 1 <= current <= total <= 1000000:
            return f'處理第 {current}／{total} 項'
        return None

    def _check_idle(self):
        if not self.closed and not self._jobs and self._on_idle:
            callback, self._on_idle = self._on_idle, None
            callback()

    def _poll(self):
        self._poll_id=None
        if self.closed:return
        completed_job = False
        progress_changed = False
        # Yield back to Tk even if an active worker continually reports progress.
        for _ in range(128):
            try: job_id,kind,value=self._queue.get_nowait()
            except queue.Empty:break
            if kind == 'progress':
                with self._progress_lock:
                    value = self._pending_progress.pop(job_id, None)
            job=self._jobs.get(job_id)
            if not job:continue
            if job[0].is_set():
                if kind != 'progress':
                    self._jobs.pop(job_id,None)
                    self._job_progress.pop(job_id, None)
                    completed_job = True
                    if job[5] is not None:
                        try:job[5]()
                        except Exception:logging.exception('Plugin cancellation callback failed: %s',self.plugin_id)
                continue
            if job[1] and not self.document_is_current(job[1]):
                job[0].set()
                if kind != 'progress':
                    self._jobs.pop(job_id,None)
                    self._job_progress.pop(job_id, None)
                    completed_job = True
                    if job[5] is not None:
                        try:job[5]()
                        except Exception:logging.exception('Plugin cancellation callback failed: %s',self.plugin_id)
                self.set_status('文件已變更，已忽略外掛背景工作結果。');continue
            if kind != 'progress':
                self._jobs.pop(job_id,None)
                self._job_progress.pop(job_id, None)
                completed_job = True
            else:
                display = self._display_progress(value)
                if self._job_progress.get(job_id) != display:
                    if display is None: self._job_progress.pop(job_id, None)
                    else: self._job_progress[job_id] = display
                    progress_changed = True
            callback=job[4] if kind=='progress' else (job[2] if kind=='success' else job[3])
            if callback is None:continue
            try:callback(value)
            except Exception:logging.exception('Plugin job callback failed: %s',self.plugin_id)
        if self._jobs:
            if self._poll_id is None:self._poll_id=self.app.root.after(40,self._poll)
        else:self._check_idle()
        if not self.closed:
            if completed_job: self._update_command_availability()
            elif progress_changed:
                update = getattr(self.app, '_update_plugin_job_controls', None)
                if callable(update):
                    try: update()
                    except Exception: logging.exception('Could not update plugin progress')

    def close(self):
        self.cancel_service_calls()
        if self.app is not None:
            registry = getattr(self.app, '_plugin_service_registry', {})
            changed = False
            for name in tuple(self._provided_services):
                if registry.get(name, {}).get('owner') is self:
                    registry.pop(name)
                    changed = True
            self._provided_services.clear()
            if changed: self._notify_registry_changed()
        self.closed=True
        with self._progress_lock:
            self._pending_progress.clear()
        self._on_idle=None
        for cancel,*_ in self._jobs.values():cancel.set()
        self._jobs.clear();self._job_progress.clear();self._subscriptions.clear()
        if self._poll_id is not None:
            try:self.app.root.after_cancel(self._poll_id)
            except Exception:pass
            self._poll_id=None
        for button in self._commands:
            try:button.destroy()
            except Exception:pass
        self._commands.clear()
        for panel in self._setting_panels:
            try:panel.destroy()
            except Exception:pass
        self._setting_panels.clear()
