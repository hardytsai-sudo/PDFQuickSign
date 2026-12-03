import threading
import tkinter as tk
from types import SimpleNamespace

from plugin_services import PluginServices


def test_display_progress_only_accepts_bounded_numeric_data():
    parse = PluginServices._display_progress
    assert parse({'percent': 37.5, 'name':'private.pdf'}) == '38%'
    assert parse({'index': 2, 'total': 5, 'name':'private.pdf'}) == '處理第 2／5 項'
    for value in ({'percent':float('nan')}, {'percent':10**500}, {'percent':True},
                  {'index':6,'total':5}, {'index':1,'total':0}, 'private.pdf'):
        assert parse(value) is None


def test_document_settings_events_and_cancelled_or_stale_jobs(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    source=tmp_path/'a.pdf';source.write_bytes(b'pdf')
    root=tk.Tk();root.withdraw()
    status=[]
    item={'doc':object(),'positions':{},'page':0}
    app=SimpleNamespace(root=root,_plugin_last_document=str(source),files={str(source):item},
        office_files={},active=str(source),status=SimpleNamespace(config=lambda **kw:status.append(kw.get('text'))))
    service=PluginServices(app,'test-plugin')
    try:
        monkeypatch.setattr('document_workspace._settings_path',lambda:tmp_path/'integrations.json')
        monkeypatch.setattr('document_workspace._json',lambda *a,**k:{'choices':[{'message':{'content':'ok'}}]})
        assert service.ask_ai([{'role':'user','content':'question'}]) == 'ok'
        service.write_settings({'view':'compact'})
        assert service.read_settings()=={'view':'compact'}
        old=service.current_document()['token']
        events=[];remove=service.subscribe('document_changed',lambda value:events.append(value))
        service.emit('document_changed',{'name':'a'});remove();service.emit('document_changed',{})
        assert events==[{'name':'a'}]
        ready=threading.Event();release=threading.Event();outputs=[]
        def work(cancel):ready.set();release.wait(2);return 'result'
        service.run_background(work,outputs.append,lambda e:outputs.append(str(e)),document_token=old)
        assert ready.wait(2)
        app.files[str(source)]={'doc':object(),'positions':{},'page':0}
        release.set()
        for thread in threading.enumerate():
            if thread.name=='PDFQS-plugin-test-plugin':thread.join(2)
        service._poll()
        assert outputs==[] and any('文件已變更' in x for x in status)
        ready.clear();release.clear()
        job=service.run_background(work,outputs.append,lambda e:outputs.append(str(e)))
        assert ready.wait(2) and service.cancel_job(job)
        release.set()
        for thread in threading.enumerate():
            if thread.name=='PDFQS-plugin-test-plugin':thread.join(2)
        service._poll()
        assert outputs==[]
    finally:
        service.close();root.destroy()


def test_stale_progress_keeps_worker_registered_until_exit(tmp_path):
    source=tmp_path/'a.pdf';source.write_bytes(b'pdf')
    root=tk.Tk();root.withdraw()
    item={'doc':object(),'positions':{},'page':0}
    app=SimpleNamespace(root=root,_plugin_last_document=str(source),files={str(source):item},
        office_files={},active=str(source),status=SimpleNamespace(config=lambda **kw:None))
    service=PluginServices(app,'stale-worker-test')
    ready=threading.Event();release=threading.Event();outputs=[];cancelled=[]
    try:
        token=service.current_document()['token']
        def work(cancel):
            cancel.report('progress');ready.set();release.wait(3);return 'late'
        job=service.run_background(work,outputs.append,outputs.append,document_token=token,
            on_progress=outputs.append,on_cancelled=lambda:cancelled.append(True))
        assert ready.wait(2)
        app.files[str(source)]={'doc':object(),'positions':{},'page':0}
        service._poll()
        assert job in service._jobs and service._jobs[job][0].is_set() and cancelled==[]
        release.set()
        for thread in threading.enumerate():
            if thread.name=='PDFQS-plugin-stale-worker-test':thread.join(2)
        service._poll()
        assert job not in service._jobs and outputs==[] and cancelled==[True]
    finally:
        release.set();service.close();root.destroy()


def test_frequent_progress_is_coalesced_without_losing_completion():
    root = tk.Tk(); root.withdraw()
    app = SimpleNamespace(root=root)
    service = PluginServices(app, 'progress-burst')
    progress = []; completed = []; errors = []
    try:
        def work(cancel):
            for i in range(100000): cancel.report(i)
            return 'done'
        service.run_background(work, completed.append, errors.append, on_progress=progress.append)
        for thread in threading.enumerate():
            if thread.name == 'PDFQS-plugin-progress-burst': thread.join(5)
        assert service._queue.qsize() <= 2
        service._poll()
        assert progress == [99999] and completed == ['done'] and not errors
        assert not service._jobs and not service._pending_progress
    finally:
        service.close(); root.destroy()
