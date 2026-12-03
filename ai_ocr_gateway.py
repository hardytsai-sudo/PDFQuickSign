"""Compatibility entry point for the extracted OCR provider."""
from plugin_library import load_provider


def _origin(ai_url): return load_provider('ocr-provider','gateway')._origin(ai_url)
def _rasterize(source): return load_provider('ocr-provider','gateway')._rasterize(source)
def _regions(pages, page_count, engine): return load_provider('ocr-provider','gateway')._regions(pages, page_count, engine)
def analyze(source, ai_url, engine): return load_provider('ocr-provider','gateway').analyze(source, ai_url, engine)
