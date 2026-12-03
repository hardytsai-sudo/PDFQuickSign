import threading
import tkinter as tk
from types import SimpleNamespace

import pytest

from plugin_services import PluginServices


def test_async_service_runs_in_worker_and_provider_cancels(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    root = tk.Tk(); root.withdraw(); app = SimpleNamespace(root=root)
    provider = PluginServices(app, 'provider'); consumer = PluginServices(app, 'consumer')
    ready = threading.Event(); release = threading.Event(); outcomes = []
    try:
        def handle(op, request, cancel):
            assert threading.current_thread() is not threading.main_thread()
            ready.set(); release.wait(4)
            return {'result':request['value']}
        remove = provider.register_async_service('demo.bpm_v1', handle)
        job = consumer.invoke_service_async('demo.bpm_v1', 'prepare', {'value':'ok'},
            outcomes.append, lambda error:outcomes.append(str(error)),
            on_cancelled=lambda:outcomes.append('cancelled'))
        assert job and ready.wait(2) and provider.has_service_calls()
        with pytest.raises(RuntimeError, match='背景工作'): remove()
        provider.cancel_service_calls()
        assert consumer._jobs[job][0].is_set()
        release.set()
        for thread in threading.enumerate():
            if thread.name == 'PDFQS-plugin-consumer': thread.join(3)
        consumer._poll()
        assert outcomes == ['cancelled'] and not provider.has_service_calls()
        remove()
        assert consumer.list_services() == []
    finally:
        release.set(); provider.close(); consumer.close(); root.destroy()


def test_async_service_success_and_size_limit(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    root = tk.Tk(); root.withdraw(); app = SimpleNamespace(root=root)
    provider = PluginServices(app, 'provider'); consumer = PluginServices(app, 'consumer')
    result = []
    try:
        provider.register_async_service('demo.job_v1', lambda op, data, cancel: {'value':data['value']})
        with pytest.raises(ValueError, match='大小'):
            consumer.invoke_service_async('demo.job_v1', 'run', {'large':'x'*70000}, result.append, result.append)
        consumer.invoke_service_async('demo.job_v1', 'run', {'value':42}, result.append, result.append)
        for thread in threading.enumerate():
            if thread.name == 'PDFQS-plugin-consumer': thread.join(3)
        consumer._poll()
        assert result == [{'value':42}] and not provider.has_service_calls()
    finally:
        provider.close(); consumer.close(); root.destroy()


def test_scheduler_failure_does_not_start_or_leak_provider_work():
    def fail_after(*args): raise RuntimeError('scheduler closed')
    app = SimpleNamespace(root=SimpleNamespace(after=fail_after))
    provider = PluginServices(app, 'provider'); consumer = PluginServices(app, 'consumer')
    called = []
    try:
        provider.register_async_service('demo.job_v1', lambda op, data, cancel: called.append(True))
        with pytest.raises(RuntimeError, match='scheduler closed'):
            consumer.invoke_service_async('demo.job_v1', 'run', {}, lambda result:None, lambda error:None)
        assert not called and not provider.has_service_calls() and not consumer._jobs
    finally:
        provider.close(); consumer.close()
