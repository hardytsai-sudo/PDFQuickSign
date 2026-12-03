"""Compatibility entry point for the extracted signature inventory."""
from plugin_library import load_provider


def __getattr__(name):
    return getattr(load_provider('signature-audit','explorer'),name)
