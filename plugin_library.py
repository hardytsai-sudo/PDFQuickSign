"""Load built-in feature providers from installed local plugin directories."""
import importlib.util
from pathlib import Path
import sys


def plugin_root():
    base=Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent
    if getattr(sys,'frozen',False) and base.name=='PDFQuickSign' and base.parent.name=='Release_cxfreeze':
        project=base.parent.parent
        if (project/'setup_cxfreeze.py').is_file():return project/'plugins'
    return base/'plugins'


def load_provider(plugin_id, module):
    allowed={('ocr-provider','gateway'),('translation-provider','service'),('chat-provider','service'),
             ('signature-audit','explorer')}
    if (plugin_id,module) not in allowed:raise ValueError('不支援的功能外掛')
    from plugin_lifecycle import retain_runtime_lock
    retain_runtime_lock(plugin_root(), plugin_id)
    path=(plugin_root()/plugin_id/(module+'.py')).resolve()
    root=(plugin_root()/plugin_id).resolve()
    if path.parent!=root or not path.is_file():
        raise RuntimeError(f'缺少功能外掛 {plugin_id}；請重新安裝或還原完整程式。')
    name='_pdfqs_provider_'+plugin_id.replace('-','_')+'_'+module
    if name in sys.modules:return sys.modules[name]
    spec=importlib.util.spec_from_file_location(name,path)
    if not spec or not spec.loader:raise RuntimeError('無法載入功能外掛：'+plugin_id)
    loaded=importlib.util.module_from_spec(spec);sys.modules[name]=loaded
    try:spec.loader.exec_module(loaded)
    except Exception:
        sys.modules.pop(name,None);raise
    return loaded
