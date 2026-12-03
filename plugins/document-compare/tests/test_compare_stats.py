"""Tests for DocumentCompare change statistics (DC-A2).

Verifies that compare() fills the optional stats dict with correct numbers,
that format_stats renders them, and that backward-compatible callers (no
stats argument) still receive the plain report string.
"""
import importlib.util
import sys
import threading
from pathlib import Path

import pymupdf

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SERVICE_PATH = PLUGIN_ROOT / 'service.py'


def _load_service():
    spec = importlib.util.spec_from_file_location('dc_service', SERVICE_PATH)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


svc = _load_service()


def _make_pdf(tmp_path, name, lines):
    path = tmp_path / name
    with pymupdf.open() as doc:
        for i, line in enumerate(lines):
            page = doc.new_page()
            page.insert_text((40, 70 + i * 20), line)
        doc.save(path)
    return path


def test_compare_returns_string_without_stats(tmp_path):
    """Backward compatibility: no stats arg -> plain string report."""
    a = _make_pdf(tmp_path, 'a.pdf', ['Hello one'])
    b = _make_pdf(tmp_path, 'b.pdf', ['Hello two'])
    output = svc.compare(a, b, threading.Event())
    assert isinstance(output, str)
    assert '-Hello one' in output and '+Hello two' in output


def test_cancel_returns_none(tmp_path):
    a = _make_pdf(tmp_path, 'a.pdf', ['x'])
    b = _make_pdf(tmp_path, 'b.pdf', ['y'])
    cancelled = threading.Event()
    cancelled.set()
    assert svc.compare(a, b, cancelled) is None


def test_stats_filled_on_known_diff(tmp_path):
    """Page 1 differs (replace), page 2 identical -> pages_changed == 1."""
    a = _make_pdf(tmp_path, 'a.pdf', ['line one', 'same'])
    b = _make_pdf(tmp_path, 'b.pdf', ['line two', 'same'])
    stats = {}
    report = svc.compare(a, b, threading.Event(), stats)
    assert isinstance(report, str)
    # Both pages have text; page 1 changed, page 2 unchanged.
    assert stats['total_pages'] == 2
    assert stats['pages_changed'] == 1
    assert stats['added_chars'] > 0
    assert stats['removed_chars'] > 0
    assert stats['unchanged_chars'] > 0
    # Similarity must be between 0 and 100.
    assert 0 < stats['similarity_pct'] < 100


def test_identical_documents_similarity_100(tmp_path):
    a = _make_pdf(tmp_path, 'a.pdf', ['same text'])
    b = _make_pdf(tmp_path, 'b.pdf', ['same text'])
    stats = {}
    svc.compare(a, b, threading.Event(), stats)
    assert stats['added_chars'] == 0
    assert stats['removed_chars'] == 0
    assert stats['unchanged_chars'] > 0
    assert stats['similarity_pct'] == 100.0
    assert stats['pages_changed'] == 0


def test_format_stats_renders_all_fields(tmp_path):
    a = _make_pdf(tmp_path, 'a.pdf', ['one'])
    b = _make_pdf(tmp_path, 'b.pdf', ['two'])
    stats = {}
    svc.compare(a, b, threading.Event(), stats)
    line = svc.format_stats(stats)
    assert '新增' in line and '刪除' in line and '未變' in line
    assert '相似度' in line and '有變更頁數' in line


def test_format_stats_empty_returns_blank():
    assert svc.format_stats({}) == ''
    assert svc.format_stats(None) == ''
