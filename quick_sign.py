import io
import os
import datetime
import json
import re
import math
import tempfile
import shutil
import logging
import sys
import subprocess
import threading
import time
import uuid
import weakref
from pathlib import Path
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk
from window_placement import center_child_window as _center_child_window
from package_profile import has_feature
# Load the PDF engine only when the first document is opened.
# This keeps the main window responsive while PyMuPDF initializes.
def _pdf_engine():
    import pymupdf
    return pymupdf

def _recommended_export_dpi(page):
    """Estimate the raster resolution of a dominant page image, in three tiers."""
    try:
        page_area=page.rect.get_area()
        images=page.get_image_info()
        candidates=[]
        for image in images:
            rect=_pdf_engine().Rect(image['bbox'])
            area=(rect & page.rect).get_area()
            if page_area and area/page_area>=0.5 and rect.width>0 and rect.height>0:
                dpi=min(float(image['width'])*72/rect.width,float(image['height'])*72/rect.height)
                candidates.append((area,dpi))
        if candidates:
            dpi=max(candidates)[1]
            return 150 if dpi<=150 else 300 if dpi<=300 else 600
    except (KeyError,TypeError,ValueError,RuntimeError):
        logging.exception('Could not estimate PDF page image resolution')
    return 300

from PIL import Image, ImageTk, ImageDraw, ImageFont, UnidentifiedImageError
# Drag-and-drop is optional at startup: a broken TkDnD binary or an incompatible
# Python version must not prevent the PDF signing window from opening.
try:
    from tkinterdnd2 import DND_FILES, DND_ALL, FileGroupDescriptor, FileGroupDescriptorW, COPY, TkinterDnD
    DND_IMPORT_ERROR = None
except Exception as _dnd_exc:
    DND_FILES = 'DND_Files'
    DND_ALL = '*'
    FileGroupDescriptor = 'FileGroupDescriptor - FileContents'
    FileGroupDescriptorW = 'FileGroupDescriptorW - FileContents'
    COPY = 'copy'
    TkinterDnD = None
    DND_IMPORT_ERROR = _dnd_exc


APP_BUILD = '2026.11.26.R49_CANVAS_TEXT_CARET'

# Bright, high-contrast themes. The existing dark design remains selectable.
# All palette choices are UI-only and do not touch the PDF rendering/export.
THEME_PALETTES = {
    '清爽藍': dict(shell='#E6EFFB', toolbar='#D6E6FA', panel='#F7FAFF', canvas='#EAF1FA',
        text='#172B46', subtle='#455E7B', edge='#B0C9E9', input='#FFFFFF',
        button='#396A9B', hover='#245D99', button_edge='#779FCC',
        tab='#4C719C', selected='#245E9F', accent='#245E9F',
        success_bg='#D4F4E8', success_fg='#115D46', badge_bg='#CADDF6',
        stage='#F7FBFF', stage_edge='#7DAADB', stage_text='#284869', stage_hint='#466884'),
    '薄荷綠': dict(shell='#E5F6EF', toolbar='#D2EFE1', panel='#F7FCF9', canvas='#ECF6F0',
        text='#153D33', subtle='#486B5F', edge='#A7D8C4', input='#FFFFFF',
        button='#267B68', hover='#166956', button_edge='#6ABAA1',
        tab='#3B806D', selected='#17755F', accent='#17755F',
        success_bg='#C9F4DA', success_fg='#145A40', badge_bg='#C4ECDC',
        stage='#F9FDFB', stage_edge='#74B89D', stage_text='#1D624B', stage_hint='#447363'),
    '暖陽橘': dict(shell='#FFF0DA', toolbar='#FFE3B9', panel='#FFFAF2', canvas='#F8F0E4',
        text='#452F19', subtle='#715940', edge='#E9C89B', input='#FFFFFF',
        button='#99601F', hover='#7B4B14', button_edge='#D4A05E',
        tab='#A17138', selected='#8B5419', accent='#865316',
        success_bg='#D9F0D8', success_fg='#205E38', badge_bg='#FFE0B4',
        stage='#FFFDF9', stage_edge='#D4A773', stage_text='#734D25', stage_hint='#806347'),
    '薰衣草紫': dict(shell='#F0EBFC', toolbar='#E5DAF8', panel='#FBF9FF', canvas='#F1EFF9',
        text='#302448', subtle='#665A7B', edge='#CBBAE8', input='#FFFFFF',
        button='#7155A9', hover='#5D4595', button_edge='#A98BD1',
        tab='#856AAD', selected='#6945A7', accent='#684CA6',
        success_bg='#DCF3E7', success_fg='#235F49', badge_bg='#E1D4FA',
        stage='#FCFAFF', stage_edge='#B39ADD', stage_text='#5C4488', stage_hint='#796A91'),
    '經典藍灰': dict(shell='#1D2D43', toolbar='#2B415F', panel='#304965', canvas='#18283E',
        text='#F5F8FF', subtle='#CEDBF0', edge='#6080A6', input='#12263E',
        button='#456384', hover='#6083AA', button_edge='#7995B8',
        tab='#304965', selected='#4774AA', accent='#9CC7FF',
        success_bg='#225C50', success_fg='#B4FFDA', badge_bg='#304965',
        stage='#131E32', stage_edge='#3B5C94', stage_text='#F5F8FF', stage_hint='#E3ECFC'),
}

ICON_SURFACE_OPTIONS = ('自動（主題推薦）', '淺色高對比', '主題深色')
TOOLBAR_SIZE_OPTIONS = ('小', '標準', '大')


def diagnostic_log_directory():
    """Return the per-user folder shared by the launcher and diagnostics UI."""
    return Path(os.getenv('LOCALAPPDATA') or os.getenv('APPDATA') or Path.home()) / 'PDFQuickSign'



class HoverTip:
    """Small, delayed tooltip for compact icon-only toolbar buttons."""
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.after_id = None
        self.popup = None
        widget.bind('<Enter>', self.schedule, add='+')
        widget.bind('<Leave>', self.hide, add='+')
        widget.bind('<ButtonPress>', self.hide, add='+')

    def schedule(self, event=None):
        self.hide()
        try:
            self.after_id = self.widget.after(560, self.show)
        except tk.TclError:
            pass

    def show(self):
        self.after_id = None
        if not self.widget.winfo_exists() or self.popup is not None:
            return
        x = self.widget.winfo_rootx() + 8
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        self.popup = tk.Toplevel(self.widget)
        self.popup.withdraw()
        self.popup.wm_overrideredirect(True)
        try:
            self.popup.wm_attributes('-topmost', True)
        except tk.TclError:
            pass
        ttk.Label(self.popup, text=self.text, padding=(8, 5),
                  relief='solid', borderwidth=1, background='#3B5574',
                  foreground='#F5F8FF').pack()
        self.popup.wm_geometry(f'+{x}+{y}')
        self.popup.deiconify()

    def hide(self, event=None):
        if self.after_id is not None:
            try:
                self.widget.after_cancel(self.after_id)
            except tk.TclError:
                pass
            self.after_id = None
        if self.popup is not None:
            try:
                self.popup.destroy()
            except tk.TclError:
                pass
            self.popup = None


def toolbar_icon(name, side=22):
    """Load the transparent dimensional icon set, with a vector fallback."""
    from theme_icons import load_theme_icon
    themed = load_theme_icon(name, side)
    if themed is not None:
        return themed
    factor = 3
    canvas = Image.new('RGBA', (side * factor, side * factor), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    ink = (247, 250, 255, 255)
    accent = (165, 215, 255, 255)
    def xy(*v): return tuple(round(q * side * factor / 24) for q in v)
    def line(*pts, color=ink, w=2.25):
        coords = [xy(*point) for point in pts]
        d.line(coords, fill=color, width=round(w * side * factor / 24), joint='curve')
    def box(x0,y0,x1,y1,color=ink,w=2.25,r=0):
        bb=xy(x0,y0,x1,y1)
        width=max(1,round(w*side*factor/24))
        if r:
            d.rounded_rectangle(bb, radius=round(r*side*factor/24), outline=color, width=width)
        else: d.rectangle(bb,outline=color,width=width)
    def fillbox(x0,y0,x1,y1,color=ink): d.rectangle(xy(x0,y0,x1,y1),fill=color)
    def arrow(x0,y0,x1,y1,color=ink):
        line((x0,y0),(x1,y1),color=color)
    if name=='pdf':
        line((6,3),(14,3),(19,8),(19,21),(6,21),(6,3)); line((14,3),(14,8),(19,8))
        line((9,15),(16,15),color=accent)
    elif name=='seal':
        # Primary document digital signature, always a single click.
        box(4,2,18,22,r=1)
        line((8,7),(15,7)); line((8,10),(13,10))
        d.ellipse(xy(11,11,22,22),outline=accent,width=max(2,round(2.2*side*factor/24)))
        line((13,17),(16,19),(20,14),color=accent,w=2.3)
    elif name=='mail':
        box(3,6,21,18,r=2); line((4,7),(12,13),(20,7),color=accent)
    elif name in ('reply', 'reply-all'):
        line((18,6),(9,6),(5,10),(9,14),color=accent)
        line((5,10),(18,10),(21,13),(21,18))
        if name=='reply-all':
            line((13,16),(9,20),(5,16),color=ink)
    elif name=='pen':
        line((5,18),(17,6),(20,9),(8,21),(4,21),(5,18),color=accent)
        line((14,9),(17,12))
    elif name=='chat':
        box(3,4,21,17,r=3)
        line((8,17),(7,21),(13,17),color=accent)
        line((7,9),(17,9),color=accent);line((7,13),(14,13))
    elif name=='pointer':
        line((5,3),(5,19),(9,15),(12,22),(15,21),(12,14),(18,14),(5,3),color=accent)
    elif name=='editor':
        # Edit mode: page outline plus a pencil, distinct from signature pen.
        box(3,3,15,20,r=1)
        line((6,8),(12,8),color=accent)
        line((6,11),(10,11),color=accent)
        line((10,19),(19,10),(22,13),(13,22),(10,22),(10,19),color=accent)
    elif name=='page':
        # Page management group (not the next-page arrow).
        box(5,3,18,21,r=1)
        line((8,8),(15,8),color=accent)
        line((8,12),(15,12),color=accent)
        line((8,16),(13,16),color=accent)
    elif name=='prev': line((15,4),(7,12),(15,20))
    elif name=='next': line((9,4),(17,12),(9,20))
    elif name in ('turn-left','turn-right'):
        # quarter-turn clockwise/counterclockwise around the centre
        bb=xy(5,5,19,19)
        d.arc(bb,15 if name=='turn-left' else 160,290 if name=='turn-left' else 435, fill=ink,width=max(2,round(2*side*factor/24)))
        if name=='turn-left': line((5,7),(4,13),(10,12),color=accent)
        else: line((20,7),(20,13),(14,11),color=accent)
    elif name=='trash':
        box(7,7,17,21,r=1); line((5,5),(19,5),color=accent)
        line((10,2),(14,2)); line((10,10),(10,18)); line((14,10),(14,18))
    elif name=='clear':
        line((3,18),(13,5),(21,12),(11,21),(3,18),color=accent)
        line((8,14),(15,19)); line((12,22),(21,22))
    elif name=='save':
        box(4,3,20,21,r=1); box(8,14,16,21,color=accent); box(8,3,16,9)
    elif name=='save-all':
        box(5,7,16,21); box(9,3,20,17,color=accent); line((12,13),(15,16),(19,10))
    elif name=='folder-audit':
        # Folder with distinct checkmark, unlike the ordinary open-folder icon.
        line((2,8),(2,20),(21,20),(21,9),(13,9),(11,6),(2,6),(2,8))
        d.ellipse(xy(9,10,22,23), outline=accent, width=max(2,round(2*side*factor/24)))
        line((12,16),(15,19),(20,13),color=accent,w=2.4)
    elif name=='folder':
        line((2,8),(2,20),(21,20),(21,9),(13,9),(11,6),(2,6),(2,8));
        line((7,14),(13,14),color=accent); line((11,11),(14,14),(11,17),color=accent)
    elif name=='settings':
        d.ellipse(xy(5,5,19,19),outline=ink,width=round(2*side*factor/24));
        d.ellipse(xy(10,10,14,14),outline=accent,width=round(2*side*factor/24));
        for ax,ay,bx,by in ((12,2,12,5),(12,19,12,22),(2,12,5,12),(19,12,22,12)):
            line((ax,ay),(bx,by))
    elif name in ('zoom-in','zoom-out'):
        d.ellipse(xy(4,4,16,16), outline=ink,width=round(2*side*factor/24))
        line((15,15),(21,21)); line((7,10),(13,10),color=accent)
        if name=='zoom-in': line((10,7),(10,13),color=accent)
    elif name=='zoom-100':
        box(3,4,21,20,r=2); line((6,12),(18,12),color=accent)
    elif name=='fit':
        for px,py,dx,dy in ((4,4,1,1),(20,4,-1,1),(4,20,1,-1),(20,20,-1,-1)):
            line((px,py),(px+dx*5,py)); line((px,py),(px,py+dy*5),color=accent)
    elif name=='stamp':
        d.ellipse(xy(4,4,20,20),outline=accent,width=max(2,round(2.2*side*factor/24)))
        d.ellipse(xy(7,7,17,17),outline=ink,width=max(1,round(1.4*side*factor/24)))
    elif name=='check-mark':
        line((4,13),(10,19),(20,6),color=accent,w=2.6)
    elif name=='cross-mark':
        line((6,6),(18,18),color=accent,w=2.6)
        line((18,6),(6,18),color=accent,w=2.6)
    else:
        box(4,4,20,20,r=3,color=accent)
        line((8,12),(16,12),color=ink); line((12,8),(12,16),color=ink)
    return canvas.resize((side,side),Image.Resampling.LANCZOS)


class QuickSign:
    def _set_window_mode(self, mode):
        # Signing and PDF editing share one document workspace. Context is
        # communicated by the visible toolbar, not as a separate app mode.
        if mode in ('簽署模式', 'PDF 編輯模式', '文件工作區'):
            self.root.title(f'PDF 快速簽名工具｜{APP_BUILD}')
        else:
            self.root.title(f'PDF 快速簽名工具｜{mode}｜{APP_BUILD}')

    def __init__(self, root, dnd_available=True, load_plugins=True):
        self.root = root
        self.dnd_available = dnd_available
        self.plugins_enabled = bool(load_plugins)
        recovered_plugins, recovery_errors = [], []
        removed_plugins, removal_errors = [], []
        if self.plugins_enabled:
            try:
                from plugin_host import recover_plugin_updates
                recovered_plugins, recovery_errors = recover_plugin_updates(self._plugin_root())
            except Exception as exc:
                logging.exception('Plugin update recovery failed')
                recovered_plugins, recovery_errors = [], [str(exc)]
            try:
                from plugin_host import process_pending_plugin_removals
                removed_plugins, removal_errors = process_pending_plugin_removals(self._plugin_root())
            except Exception as exc:
                logging.exception('Pending plugin removal failed')
                removed_plugins, removal_errors = [], [str(exc)]
        root.title(f'PDF 快速簽名工具｜{APP_BUILD}')
        icon_path = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent / 'PDFQuickSign.ico'
        if icon_path.is_file():
            try:
                root.iconbitmap(default=str(icon_path))
            except tk.TclError:
                logging.exception('Unable to load application icon')
        root.geometry('1150x850')
        self.files = {}  # PDF tabs: {doc, page, positions, tab}
        self.office_files = {}  # Native Office documents: path -> {tab}; never converted to PDF
        self.office_signed_outputs = {}  # imported Office source -> verified signed OOXML copy
        self._document_workspace = None
        self._document_workspace_source = None
        self._document_tool_tabs = {}
        self._translation_progress_tab = None
        self._ocr_progress_tab = None
        self._plugin_tabs = {}
        self._ribbon_plugin_specs = {}
        self._ribbon_plugin_instances = {}
        self._active_ribbon_plugin_id = None
        self._removed_plugin_ids = set()
        self._plugin_command_runs = {}
        self._plugin_worker_watches = set()
        self._declared_toolbar_buttons = []
        self._declared_toolbar_commands = {}
        self._plugin_settings_drafts = {}
        self._plugin_setting_forms = {}
        self._plugin_toolbar_vars = {}
        self._plugin_settings_baselines = {}
        self._plugin_secret_entries = {}
        self._plugin_secret_status = {}
        self._plugin_last_document = None
        self._plugin_notice_pending = False
        self._workspace_busy = False
        self._mermaid_preview_path = None
        self._mermaid_preview_photo = None
        self._active_office_path = None
        self._office_plugin_state = None
        self.last_saved = {}  # source path -> actual signed PDF; no guessed filename
        self.confirmed_outputs = {}  # source -> (separate confirmed PDF, digest of current draft)
        self.outlook_session = None  # bound to exactly one mail, never inferred at reply time
        self.reply_draft_opened = False
        self.active = None
        self.signature = None
        self.sig_preview = None
        self.page_preview = None
        self.dragging = None
        self._placement_armed = False
        self.drag_offset = (0.0, 0.0)
        self._resize_changed = False
        self.config_path = os.path.join(os.getenv('APPDATA') or os.path.expanduser('~'), 'PDFQuickSign', 'settings.json')
        self.signature_path = tk.StringVar(value='')
        self.profile_choice = tk.StringVar(value='橫簽')
        self.profiles = {}
        self._applying_profile = False
        self._signature_cache = {}
        self._stamp_art_cache = {}

        self.zoom = 1.0
        self.fit = True
        self.page_origin = (0, 0)
        self.page_image_size = (0, 0)
        # Outlook 提供的虛擬附件由 tkDnD 萃取後可能只存在暫存區；
        # 複製到此工作階段私有目錄，直到關閉程式才清理，避免分頁切換或儲存時遺失來源。
        self.attachment_cache = tempfile.TemporaryDirectory(prefix='PDFQuickSign_attachment_')
        self.editor_cache = tempfile.TemporaryDirectory(prefix='PDFQuickSign_editor_')
        self._pdf_editor = None
        self._editing_source_tab = None
        self._editing_canvas_view = None
        self._accepting_editor_handoff = False
        self._last_config = ''
        self._drawing = False
        self._save_timer = None
        self._autosave_timer = None
        self._autosave_pending = set()
        self.autosave_enabled = tk.BooleanVar(value=True)
        self.output_dir = tk.StringVar(value=os.path.join(os.path.expanduser('~'), 'Documents', '已簽名PDF'))
        self.width_mm = tk.DoubleVar(value=35)
        self.stamp_kind = tk.StringVar(value='image')
        self.stamp_text = tk.StringVar(value='')
        self.stamp_color = tk.StringVar(value='#202020')
        self.stamp_kind_label = tk.StringVar(value='圖片簽名')
        self.date_enabled = tk.BooleanVar(value=True)
        self.date_value = tk.StringVar(value=datetime.date.today().strftime('%Y/%m/%d'))
        self.date_auto = tk.BooleanVar(value=True)
        self.date_font_size = tk.IntVar(value=12)
        # Export quality affects only flattened signed pages, not screen zoom.
        self.export_dpi = tk.IntVar(value=300)
        self.export_dpi_auto = tk.BooleanVar(value=False)
        self.date_dx = tk.DoubleVar(value=12)
        self.date_dy = tk.DoubleVar(value=6)
        self.mode = tk.StringVar(value='signature')  # legacy setting / API compatibility
        self.adjust_date = tk.BooleanVar(value=False)
        self.theme_choice = tk.StringVar(value='清爽藍')
        self.icon_surface_choice = tk.StringVar(value=ICON_SURFACE_OPTIONS[0])
        self.toolbar_size_choice = tk.StringVar(value='標準')
        self.compact_mode = tk.BooleanVar(value=True)
        self._outlook_prompted = False
        self._settings_open = False
        self._menu_refs = []
        self._advanced_toolbar_buttons = []
        self._theme_original_colors = weakref.WeakKeyDictionary()
        self._icon_images = {}
        self._toolbar_icon_widgets = []
        self._responsive_toolbar_density = None
        self._responsive_toolbar_meta = {}
        self._tooltips = []
        self._saved_window_geometry = None
        self.load_settings()
        self.adjust_date.set(self.mode.get() == 'date')
        self.mode.trace_add('write', self._sync_adjustment_from_mode)
        # Modern dark application shell, based on the supplied HTML reference.
        # Keep the native OS title bar and the existing signing/Outlook engine.
        self._configure_theme()
        self.root.configure(bg='#1D2D43')
        root.geometry(self._saved_window_geometry or '1250x870')
        root.minsize(920, 620)
        root.bind('<Configure>', self._remember_window_geometry, add='+')

        # Mode/build information lives in the native Windows title only.
        # Allow natural height propagation so multi-row editor/format toolbars
        # never clip or overlap the document viewport.
        toolbar = tk.Frame(root, bg='#2B415F')
        toolbar.pack(fill='x')
        self._main_toolbar = toolbar
        self._signing_toolbar = toolbar
        toolbar_shell=tk.Frame(toolbar,bg='#2B415F')
        toolbar_shell.pack(fill='both',expand=True,padx=6,pady=2)
        toolbar_shell.grid_rowconfigure(0,weight=1)
        toolbar_shell.grid_columnconfigure(1,weight=1)
        self._toolbar_left=tk.Button(toolbar_shell,text='‹',command=lambda:self._scroll_toolbar(-1),
             bg='#DCE8F5',fg='#173754',relief='flat',bd=0,width=2,cursor='hand2')
        self._toolbar_right=tk.Button(toolbar_shell,text='›',command=lambda:self._scroll_toolbar(1),
             bg='#DCE8F5',fg='#173754',relief='flat',bd=0,width=2,cursor='hand2')
        self._toolbar_canvas=tk.Canvas(
            toolbar_shell,bg='#2B415F',highlightthickness=0,
            height=self._toolbar_metrics()['ribbon_height'])
        self._toolbar_canvas.grid(row=0,column=1,sticky='nsew')
        bar=tk.Frame(self._toolbar_canvas,bg='#2B415F')
        self._toolbar_window=self._toolbar_canvas.create_window(0,0,window=bar,anchor='nw')
        tab_strip = tk.Frame(bar, bg='#D6E6FA')
        tab_strip.pack(fill='x')
        command_row = tk.Frame(bar, bg='#F7FAFF')
        command_row.pack(fill='x', pady=(1, 0))
        self._toolbar_tab_strip = tab_strip
        self._toolbar_command_row = command_row
        bar.bind('<Configure>',self._update_toolbar_overflow)
        self._toolbar_canvas.bind('<Configure>',self._update_toolbar_overflow)
        self._toolbar_canvas.bind('<MouseWheel>',lambda e:self._scroll_toolbar(-1 if e.delta>0 else 1))
        self._signing_toolbar_bar = toolbar_shell
        self._signing_toolbar_content = bar
        self._pdf_editor_toolbar_host = tk.Frame(toolbar, bg='#2B415F')

        # Global actions stay visible; task-specific commands live in three
        # clearly named scenario menus: Sign, Preview and PDF Edit.
        self._quick_open_button = self._icon_button(
            command_row, 'pdf', self._open_current_context,
            '開啟文件（依目前工作區／外掛自動切換）')
        self._quick_save_button = self._icon_button(command_row, 'save', self.save_current,
                                                    '儲存目前文件（Ctrl+S）')
        self._quick_sign_button = self._icon_button(
            command_row, 'seal', self.sign_active_document,
            '對目前 PDF／Office 文件進行數位簽章', label='數位簽章',
            style='PDFQuickSign.Icon.TButton')
        self._toolbar_groups = {}
        self._toolbar_group_buttons = {}
        self._active_toolbar_group = None
        def toggle_toolbar_group(name):
            selected = name
            for key, frame in self._toolbar_groups.items():
                frame.pack_forget()
            if selected:
                self._toolbar_groups[selected].pack(side='left', before=self._toolbar_group_anchor)
            self._active_toolbar_group = selected
            self._sync_toolbar_group_colors()
            self._update_toolbar_overflow()
        self._toggle_toolbar_group = toggle_toolbar_group
        for name, icon_name in (('簽署', 'pen'), ('預覽', 'preview-eye'), ('文件', 'page'),
                                ('PDF 編輯', 'editor')):
            image = ImageTk.PhotoImage(toolbar_icon(icon_name, self._toolbar_metrics()['icon']), master=self.root)
            self._icon_images[f'group:{name}'] = image
            button = tk.Button(tab_strip, text=name, image=image, compound='left',
                bg='#D6E6FA', fg='#172B46', activebackground='#F7FAFF',
                activeforeground='#172B46', relief='flat', bd=0,
                highlightthickness=0, padx=12, pady=2, cursor='hand2',
                font=('Microsoft JhengHei UI', 10),
                command=lambda group=name: self._activate_toolbar_tab(group))
            button.pack(side='left', padx=1)
            self._toolbar_icon_widgets.append((button, icon_name, 'group'))
            self._tooltips.append(HoverTip(button, name + '工具：點選展開或收合'))
            self._toolbar_group_buttons[name] = button
            if name != 'PDF 編輯':
                self._toolbar_groups[name] = tk.Frame(
                    command_row, bg='#F7FAFF', bd=0, highlightthickness=1,
                    highlightbackground='#B0C9E9')
        self._toolbar_group_anchor = tk.Frame(command_row, bg='#B0C9E9', width=1)
        self._toolbar_group_anchor.pack(side='left')
        sign_bar = self._toolbar_groups['簽署']
        preview_bar = self._toolbar_groups['預覽']
        document_bar = self._toolbar_groups['文件']
        self._digital_sign_button = self._quick_sign_button

        self._toolbar_divider(sign_bar)
        sign_menu = self._category_menu(
            sign_bar, '更多', 'more', '放置簽名、數位簽章、憑證與會簽流程')
        sign_plugin_menu = tk.Menu(sign_menu, tearoff=False)
        sign_menu.add_cascade(label='外掛簽署命令', menu=sign_plugin_menu)
        sign_plugin_menu.configure(postcommand=lambda:self._populate_plugin_commands(sign_plugin_menu, 'sign'))
        sign_menu.add_command(label='放置簽名：切換橫簽', command=lambda: self._choose_profile('橫簽'))
        sign_menu.add_command(label='放置簽名：切換直簽', command=lambda: self._choose_profile('直簽'))
        sign_menu.add_command(label='選擇目前 Profile 簽名圖…', command=self.pick_signature)
        sign_menu.add_command(label='簽名與日期設定…', command=lambda: self.show_settings('簽名'))
        sign_menu.add_command(label='刪除選取簽名  Delete', command=self.delete_selected)
        sign_menu.add_command(label='清除此頁簽名', command=self.clear_page)
        sign_menu.add_separator()
        sign_menu.add_command(label='階段簽署留證（暫不加 Adobe 數位簽章）…', command=self.confirm_document_signoff)
        sign_menu.add_command(label='最終／獨立數位簽章（Adobe CA）…', command=self.seal_for_adobe)
        cert_menu = tk.Menu(sign_menu, tearoff=False)
        sign_menu.add_cascade(label='憑證', menu=cert_menu)
        cert_menu.add_command(label='申請個人憑證（AD CS）…', command=self.request_personal_certificate)
        cert_menu.add_command(label='管理 Windows 個人憑證…', command=self.manage_personal_certificates)
        audit_menu = tk.Menu(sign_menu, tearoff=False)
        sign_menu.add_cascade(label='會簽與查驗', menu=audit_menu)
        audit_menu.add_command(label='驗證／匯出 PDF 稽核證據…', command=self.inspect_audit_evidence)
        audit_menu.add_command(label='合併平行會簽結果…', command=self.merge_parallel_signoffs)
        outlook_menu = tk.Menu(sign_menu, tearoff=False)
        if has_feature('outlook'):
            sign_menu.add_cascade(label='Outlook', menu=outlook_menu)
        outlook_menu.add_command(label='匯入所選郵件附件', command=self.import_from_outlook)
        outlook_menu.add_command(label='回覆附檔（不寄出）', command=lambda: self.save_and_reply(False), state='disabled')
        self._reply_menu_index = outlook_menu.index('end')
        outlook_menu.add_command(label='全部回覆附檔（不寄出）', command=lambda: self.save_and_reply(True), state='disabled')
        self._reply_all_menu_index = outlook_menu.index('end')
        outlook_menu.add_command(label='取消簽署／退回原件（不寄出）',
                              command=self.reply_without_signing, state='disabled')
        self._reply_cancel_menu_index = outlook_menu.index('end')
        self.reply_menu = outlook_menu
        self._menu_refs.extend((None, menu) for menu in (sign_plugin_menu, cert_menu, audit_menu, outlook_menu))
        stamp_menu = self._category_menu(
            sign_bar, '簽名／蓋章', 'stamp',
            '統一選擇圖片簽名（橫簽／直簽）或各類印章；放置後自動切回選取模式（按住 Shift 可連續放置）')
        self._sign_tool_button = stamp_menu.master
        self._stamp_tool_button = stamp_menu.master
        stamp_menu.add_command(
            label='橫簽（圖片簽名）',
            command=lambda: self._choose_visual_preset('橫簽', 'image'))
        stamp_menu.add_command(
            label='直簽（圖片簽名）',
            command=lambda: self._choose_visual_preset('直簽', 'image'))
        stamp_menu.add_separator()
        for stamp_key, stamp_label in (
            ('round', '圓形章'),
            ('round_date', '圓形日期章'),
            ('rect', '原子章（長方形）'),
            ('text', '純文字章'),
            ('hybrid', '圖片＋文字章'),
        ):
            stamp_menu.add_command(
                label=stamp_label,
                command=lambda k=stamp_key: self._choose_stamp_tool(k))
        stamp_menu.add_separator()
        stamp_menu.add_command(
            label='選擇簽名 PNG 圖片…',
            command=self.pick_signature)
        stamp_menu.add_command(
            label='自訂印章文字與顏色…',
            command=lambda: self.show_settings('簽名'))
        self._check_tool_button = self._icon_button(
            sign_bar, 'check-mark', lambda:self._choose_stamp_tool('check'),
            '放置打勾標記', label='打勾')
        self._cross_tool_button = self._icon_button(
            sign_bar, 'cross-mark', lambda:self._choose_stamp_tool('cross'),
            '放置打叉標記', label='打叉')
        self._select_tool_button = self._icon_button(
            sign_bar, 'pointer', self._select_pointer_mode,
            '選取、移動或縮放既有標記', label='選取')
        self._delete_tool_button = self._icon_button(
            sign_bar, 'trash', self.delete_selected,
            '刪除畫布上目前選取的簽名或印章（Delete）', label='刪除')
        self._quick_edit_button = self._toolbar_group_buttons['PDF 編輯']
        self.profile_combo = ttk.Combobox(sign_bar, textvariable=self.profile_choice,
                      values=tuple(self.profiles), state='readonly', width=9,
                      style='PDFQuickSign.Toolbar.TCombobox')
        self.profile_combo.pack(side='left', padx=(3, 1), pady=4)
        self.profile_combo.bind('<<ComboboxSelected>>', self._on_profile_select)
        self._tooltips.append(HoverTip(self.profile_combo, '目前使用的簽名 Profile（可快速切換直簽／橫簽）'))
        self._open_output_button = self._icon_button(
            sign_bar, 'folder', self.open_output,
            '開啟已簽名 PDF 輸出資料夾', label='開啟資料夾')
        sign_menu.master.pack_configure(side='left', padx=2, after=self._open_output_button)

        self._toolbar_divider(preview_bar)
        preview_menu = self._category_menu(preview_bar, '更多', 'more', '翻頁、跳頁與縮放 PDF 預覽')
        preview_menu.add_command(label='上一頁  Page Up', command=lambda: self.change_page(-1))
        preview_menu.add_command(label='下一頁  Page Down', command=lambda: self.change_page(1))
        preview_menu.add_separator()
        preview_menu.add_command(label='符合視窗', command=self.zoom_fit)
        preview_menu.add_command(label='100%', command=self.zoom_100)
        preview_menu.add_command(label='放大', command=lambda: self.change_zoom(1.25))
        preview_menu.add_command(label='縮小', command=lambda: self.change_zoom(.8))
        preview_plugin_menu = tk.Menu(preview_menu, tearoff=False)
        preview_menu.add_cascade(label='外掛預覽命令', menu=preview_plugin_menu)
        preview_plugin_menu.configure(postcommand=lambda:self._populate_plugin_commands(preview_plugin_menu, 'preview'))
        self._menu_refs.append((None, preview_plugin_menu))
        self._previous_page_button = self._icon_button(
            preview_bar, 'prev', lambda: self.change_page(-1),
            '上一頁（Page Up）', label='上一頁')
        self.page_number = tk.StringVar(value='—')
        self.page_total = tk.StringVar(value='/ —')
        jump = ttk.Entry(preview_bar, textvariable=self.page_number, width=4, justify='center',
                         style='PDFQuickSign.Toolbar.TEntry')
        jump.pack(side='left', padx=(2, 1), pady=4)
        jump.bind('<Return>', self.goto_page)
        jump.bind('<FocusOut>', self.goto_page)
        tk.Label(preview_bar, textvariable=self.page_total, bg='#2B415F', fg='#CEDBF0',
                 font=('Consolas', 10)).pack(side='left', padx=(1, 1))
        next_page_button = self._icon_button(
            preview_bar, 'next', lambda: self.change_page(1),
            '下一頁（Page Down）', label='下一頁')
        self._next_page_button = next_page_button
        self._zoom_out_button = self._icon_button(
            preview_bar, 'zoom-out', lambda: self.change_zoom(.8),
            '縮小 PDF 預覽', label='縮小')
        self._zoom_in_button = self._icon_button(
            preview_bar, 'zoom-in', lambda: self.change_zoom(1.25),
            '放大 PDF 預覽', label='放大')
        self._split_compare_button = self._icon_button(
            preview_bar, 'compare', self.toggle_split_compare,
            '左右均分並排預覽比較兩份 PDF，支援同步捲動', label='左右比較')
        preview_menu.master.pack_configure(side='left', padx=2, after=self._split_compare_button)

        self._toolbar_divider(document_bar)
        edit_menu = self._category_menu(document_bar, '更多', 'more', '頁面整理、外掛及文件工具')
        self._icon_button(document_bar, 'page', self.open_page_transfer, '跨文件頁面整理', label='整理頁面')
        edit_menu.master.pack_configure(side='left', padx=2)
        edit_menu.add_command(label='顯示 PDF 編輯工具列…', command=self.open_pdf_editor)
        edit_menu.add_command(label='跨文件頁面整理…',command=self.open_page_transfer)
        plugin_menu=tk.Menu(edit_menu,tearoff=False)
        edit_menu.add_cascade(label='本機外掛',menu=plugin_menu)
        plugin_menu.configure(postcommand=lambda:self._populate_plugin_menu(plugin_menu))
        document_menu=tk.Menu(edit_menu,tearoff=False)
        edit_menu.add_cascade(label='文件工具',menu=document_menu)
        contributed_menu = tk.Menu(document_menu, tearoff=False)
        document_menu.add_cascade(label='外掛文件命令', menu=contributed_menu)
        contributed_menu.configure(postcommand=lambda:self._populate_plugin_commands(contributed_menu, 'document'))
        self._menu_refs.extend((None, menu) for menu in (plugin_menu, document_menu, contributed_menu))
        edit_menu.add_separator()
        edit_menu.add_command(label='目前頁向左旋轉 90°', command=lambda: self.rotate_page(-90))
        edit_menu.add_command(label='目前頁向右旋轉 90°', command=lambda: self.rotate_page(90))

        self._plugin_group_more_buttons = {'簽署':sign_menu.master, '預覽':preview_menu.master,
                                           '文件':edit_menu.master}
        self._toolbar_divider(command_row)
        save_menu = self._category_menu(command_row, '儲存選項', 'save-options', '其他儲存功能與輸出位置', icon_only=True)
        save_menu.master.pack_configure(side='left', padx=2, after=self._quick_save_button)
        save_menu.add_command(label='儲存目前文件', command=self.save_current)
        save_menu.add_command(label='儲存所有文件', command=self.save_all)
        save_menu.add_command(label='開啟輸出資料夾', command=self.open_output)
        save_menu.add_separator()
        save_menu.add_command(label='輸出 DPI 與目錄設定…', command=lambda: self.show_settings('輸出'))
        # Standard mode exposes extra shortcuts, but never another row.
        self._active_toolbar_group = '簽署'
        self._toolbar_groups['簽署'].pack(side='left', before=self._toolbar_group_anchor, padx=4)
        self._sync_toolbar_group_colors()
        self._sync_compact_toolbar()
        self._main_toolbar.configure(height=self._toolbar_metrics()['ribbon_height']+4)
        self._toolbar_canvas.configure(height=self._toolbar_metrics()['ribbon_height'])

        # Tabs and document canvas share the same expandable left workspace.
        workspace = tk.Frame(root, bg='#18283E')
        workspace.pack(fill='both', expand=True)
        self._workspace_frame = workspace
        editor = tk.Frame(workspace, bg='#18283E')
        editor.pack(side='left', fill='both', expand=True)
        self._signing_canvas_frame = editor
        self._main_viewer = editor
        self._pdf_editor_host = tk.Frame(workspace, bg='#18283E')
        self._embedded_editor_host = self._pdf_editor_host

        self.settings_sidebar = tk.Frame(workspace, bg='#304965', width=296,
                                         highlightbackground='#6080A6', highlightthickness=1)
        self.settings_sidebar.pack_propagate(False)
        sidebar_header = tk.Frame(self.settings_sidebar, bg='#2B415F')
        sidebar_header.pack(fill='x')
        tk.Label(sidebar_header, text='  設定', bg='#2B415F', fg='#F5F8FF',
                 font=('Microsoft JhengHei UI', 11, 'bold')).pack(side='left', pady=10)
        close_btn = ttk.Button(sidebar_header, text='×', width=3, command=self.hide_settings,
                               style='PDFQuickSign.Danger.TButton', cursor='hand2')
        close_btn.pack(side='right', padx=8, pady=5)
        self._tooltips.append(HoverTip(close_btn, '關閉設定面板，恢復最大 PDF 預覽'))
        optional_settings = []
        if has_feature('outlook'):
            optional_settings.append('Outlook')
        self._settings_groups = {'簽署設定': ('簽名', '日期'),
                                 '檔案與介面': ('輸出', '外觀')}
        if optional_settings:
            self._settings_groups['連線與整合'] = tuple(optional_settings)
        self._settings_groups['外掛'] = ('外掛',)
        self.settings_group = ttk.Combobox(self.settings_sidebar, state='readonly',
                                           values=tuple(self._settings_groups))
        self.settings_group.pack(fill='x', padx=6, pady=(8, 0))
        self.settings_group.bind('<<ComboboxSelected>>', lambda _e: self._select_settings_group(self.settings_group.get()))
        self.settings_tabs = ttk.Notebook(self.settings_sidebar)
        self.settings_tabs.pack(fill='both', expand=True, padx=6, pady=(5, 10))
        self._refreshing_plugin_settings = False
        self.settings_tabs.bind('<<NotebookTabChanged>>', self._on_settings_tab_changed)
        self._settings_pages = {}
        self._settings_tab_hosts = {}
        self._settings_canvases = {}
        visible_settings = {'簽名', '日期', '輸出', '外觀', '外掛', *optional_settings}
        for name in ('簽名', '日期', '輸出', '外觀', 'AI API', 'Outlook', '外掛'):
            host = tk.Frame(self.settings_tabs, bg='#304965')
            canvas = tk.Canvas(host, bg='#304965', highlightthickness=0, borderwidth=0)
            scroll = ttk.Scrollbar(host, orient='vertical', command=canvas.yview,
                                   style='PDFQuickSign.Dark.Vertical.TScrollbar')
            canvas.configure(yscrollcommand=scroll.set)
            canvas.pack(side='left', fill='both', expand=True)
            scroll.pack(side='right', fill='y')
            frame = tk.Frame(canvas, bg='#304965')
            window = canvas.create_window((0, 0), window=frame, anchor='nw')
            frame.bind('<Configure>', lambda _e, c=canvas:
                       c.configure(scrollregion=c.bbox('all')))
            canvas.bind('<Configure>', lambda e, c=canvas, w=window:
                        c.itemconfigure(w, width=e.width))
            if name in visible_settings:
                self.settings_tabs.add(host, text=name)
            self._settings_tab_hosts[name] = host
            self._settings_pages[name] = frame
            self._settings_canvases[name] = canvas
        self._build_settings_pages()
        plugin_page = self._settings_pages['外掛']
        ttk.Label(plugin_page, text='已安裝外掛', font=('Microsoft JhengHei UI', 10, 'bold')).pack(anchor='w', padx=8, pady=(8, 2))
        controls = ttk.Frame(plugin_page)
        controls.pack(fill='x', padx=6)
        ttk.Button(controls, text='重新整理', command=self._refresh_plugin_settings).pack(side='left', padx=2)
        ttk.Button(controls, text='開啟資料夾', command=self._open_plugin_folder).pack(side='left', padx=2)
        install_controls = ttk.Frame(plugin_page)
        install_controls.pack(fill='x', padx=6, pady=(4, 0))
        ttk.Button(install_controls, text='安裝 ZIP', command=lambda:self._install_plugin_dialog('zip')).pack(side='left', padx=2)
        ttk.Button(install_controls, text='安裝資料夾', command=lambda:self._install_plugin_dialog('folder')).pack(side='left', padx=2)
        update_controls = ttk.Frame(plugin_page)
        update_controls.pack(fill='x', padx=6, pady=(4, 0))
        ttk.Button(update_controls, text='更新 ZIP', command=lambda:self._update_plugin_dialog('zip')).pack(side='left', padx=2)
        ttk.Button(update_controls, text='更新資料夾', command=lambda:self._update_plugin_dialog('folder')).pack(side='left', padx=2)
        ttk.Button(plugin_page, text='還原更新備份', command=self._rollback_plugin_dialog).pack(anchor='w', padx=8, pady=(4, 0))
        ttk.Label(plugin_page, text='可直接複製含 plugin.json 的外掛資料夾至下列位置，完成後按「重新整理」。同一外掛 ID 不可重複。',
                  wraplength=250, justify='left').pack(anchor='w', padx=8, pady=(4, 0))
        self._plugin_settings_list = ttk.Frame(plugin_page)
        self._plugin_settings_list.pack(fill='x', padx=6, pady=4)
        self._plugin_expanded_ids = set()
        self._plugin_category_panels = {}
        setting_categories = [('signature', '簽名'), ('date', '日期'), ('output', '輸出'),
                              ('appearance', '外觀')]
        setting_categories.append(('ai', 'AI API'))
        if has_feature('outlook'):
            setting_categories.append(('outlook', 'Outlook'))
        for category, name in setting_categories:
            category_panel = ttk.Frame(self._settings_pages[name])
            category_panel.pack(fill='x', padx=6, pady=4)
            self._plugin_category_panels[category] = category_panel
        ttk.Label(plugin_page,text='已開啟外掛的設定會顯示於下方。',wraplength=260).pack(anchor='w',padx=8,pady=8)
        self._select_settings_group('簽署設定')

        self._install_closable_tabs_style()
        self.tabs = ttk.Notebook(editor, style='PDFQuickSign.TNotebook')
        self.tabs.pack(fill='x', padx=7, pady=(5, 0))
        self.tabs.bind('<<NotebookTabChanged>>', self.on_tab)
        self.tabs.bind('<Button-1>', self.on_tab_left_click)
        self.tabs.bind('<Button-2>', self.on_tab_middle_click)
        root.bind('<Control-w>', lambda e: self.close_current_tab())
        root.bind('<Delete>', self.delete_selected)
        root.bind('<BackSpace>', self.delete_selected)
        root.bind('<Prior>', lambda e: self.change_page(-1))
        root.bind('<Next>', lambda e: self.change_page(1))
        root.bind('<Control-s>', lambda e: self.save_current())

        viewer = tk.Frame(editor, bg='#18283E')
        viewer.pack(fill='both', expand=True, padx=7, pady=(2, 0))
        self._plugin_viewer = viewer
        # Office occupies the SAME document viewport, not another app window.
        # Office's actual editor remains Word/Excel/PowerPoint to protect OOXML fidelity.
        self._office_panel = tk.Frame(viewer, bg='#18283E')
        tk.Label(self._office_panel, text='Office 文件', bg='#18283E', fg='#F5F8FF',
                 font=('Microsoft JhengHei UI', 19, 'bold')).pack(pady=(65, 14))
        self._office_path_label = tk.Label(self._office_panel, text='', bg='#18283E',
                 fg='#D3E2FA', wraplength=750, font=('Microsoft JhengHei UI', 11))
        self._office_path_label.pack(pady=(0, 16))
        tk.Label(self._office_panel,
                 text='預覽與修改使用 Word／Excel／PowerPoint 原生編輯器，保留排版、公式與物件。\n數位簽章建立可驗證的 Office 原生簽署副本；不轉 PDF、不覆寫原稿。',
                 bg='#18283E', fg='#9CC7FF',
                 font=('Microsoft JhengHei UI', 10)).pack(pady=9)
        ttk.Button(self._office_panel, text='使用 Office 預覽／直接編輯',
                   command=self.edit_active_office_file).pack(pady=8)
        for widget in (self._office_panel, *self._office_panel.winfo_children()):
            widget.bind('<Button-3>', self.on_office_context)
        self._build_document_tools_panel(viewer)
        self.canvas = tk.Canvas(viewer, bg='#18283E', highlightthickness=0,
                                xscrollincrement=10, yscrollincrement=10)
        vert = ttk.Scrollbar(viewer, orient='vertical', command=self.canvas.yview,
                             style='PDFQuickSign.Dark.Vertical.TScrollbar')
        hori = ttk.Scrollbar(viewer, orient='horizontal', command=self.canvas.xview,
                             style='PDFQuickSign.Dark.Horizontal.TScrollbar')
        # Keep scrollbars permanently gridded so zooming or switching pages
        # never triggers <Configure> jitter on the PDF canvas.
        self.canvas.configure(yscrollcommand=vert.set, xscrollcommand=hori.set)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        vert.grid(row=0, column=1, sticky='ns')
        hori.grid(row=1, column=0, sticky='ew')
        viewer.rowconfigure(0, weight=1)
        viewer.columnconfigure(0, weight=1)
        self.canvas.bind('<Button-1>', self.on_press)
        self.canvas.bind('<Button-3>', self.on_canvas_context)
        self.canvas.bind('<B1-Motion>', self.on_move)
        self.canvas.bind('<Motion>', self.on_pointer_motion)
        self.canvas.bind('<Leave>', lambda _e: self._clear_placement_preview())
        self.canvas.bind('<ButtonRelease-1>', self.on_release)
        self.canvas.bind('<Configure>', lambda e: self.render())
        self.canvas.bind('<Control-MouseWheel>', self.on_zoom_wheel)
        self.canvas.bind('<MouseWheel>', self.on_scroll_wheel)
        self.canvas.bind('<Button-4>', lambda e: self.canvas.yview_scroll(-2,'units'))
        self.canvas.bind('<Button-5>', lambda e: self.canvas.yview_scroll(2,'units'))
        self.canvas.bind('<Button-2>', lambda e: self.canvas.scan_mark(e.x,e.y))
        self.canvas.bind('<B2-Motion>', lambda e: self.canvas.scan_dragto(e.x,e.y,gain=1))

        footer = tk.Frame(root, bg='#1D2D43', height=31)
        footer.pack(fill='x', side='bottom')
        footer.pack_propagate(False)
        tk.Label(footer, text='  ●  就緒', fg='#B4FFDA', bg='#1D2D43',
                 font=('Microsoft JhengHei UI', 9, 'bold')).pack(side='left')
        self.status = ttk.Label(footer, text='拖入 PDF／Office，或用「簽署」選單匯入 Outlook 附件',
                                style='PDFQuickSign.Status.TLabel')
        self.status.pack(side='left', fill='x', expand=True, padx=11)
        self.zoom_label = ttk.Label(footer, text='自動', style='PDFQuickSign.StatusDim.TLabel', width=6)
        self.zoom_label.pack(side='right', padx=(4, 10))
        self.drop_state = ttk.Label(footer, style='PDFQuickSign.StatusDim.TLabel')
        self.drop_state.pack(side='right', padx=10)
        if self.dnd_available:
            self.dnd_available = self.register_pdf_drop_targets()
        if self.dnd_available:
            self.drop_state.configure(text='拖放已啟用')
        else:
            self.drop_state.configure(text='拖放未啟用｜可按「開啟 PDF」')
        if os.name == 'nt':
            try:
                import ctypes
                if ctypes.windll.shell32.IsUserAnAdmin():
                    self.drop_state.configure(text='⚠ 管理員模式可能阻擋 Outlook 拖放')
            except (AttributeError, OSError):
                pass
        for field in ('width_mm', 'stamp_kind', 'stamp_text', 'stamp_color',
                      'date_enabled', 'date_value', 'date_font_size',
                      'export_dpi', 'date_dx', 'date_dy', 'date_auto',
                      'output_dir', 'signature_path'):
            getattr(self, field).trace_add(
                'write', lambda *_args, field=field: self.setting_changed(field))
        self.restore_signature()
        self._switch_theme(persist=False)
        self._refresh_plugin_toolbar()
        self._plugin_watch_signature = self._plugin_inventory_signature()
        self._plugin_watch_candidate = None
        if self.plugins_enabled:
            root.after(1500, self._poll_plugin_inventory)
        if recovered_plugins or recovery_errors or removed_plugins or removal_errors:
            details = []
            if recovered_plugins:
                details.append('已還原中斷更新的外掛：' + '、'.join(recovered_plugins))
            if recovery_errors:
                details.append('部分外掛需要檢查：\n' + '\n'.join(recovery_errors))
            if removed_plugins:
                details.append('已移除並保留備份：\n' + '\n'.join(item['id'] + '：' + str(item['backup']) for item in removed_plugins))
            if removal_errors:
                details.append('待移除外掛尚未處理：\n' + '\n'.join(removal_errors))
            root.after_idle(lambda text='\n\n'.join(details):
                            messagebox.showwarning('外掛更新復原', text, parent=root))
        root.protocol('WM_DELETE_WINDOW', self.close)
        self._build_main_menus()
        self._sync_context_toolbar()

    def _build_main_menus(self):
        """Keep common file operations and plugin installation discoverable."""
        bar = tk.Menu(self.root, tearoff=False)
        file_menu = tk.Menu(bar, tearoff=False, postcommand=self._update_main_menus)
        file_menu.add_command(label='新增空白 PDF', command=self._new_blank_pdf)
        file_menu.add_command(label='開啟…', command=self._open_current_context, accelerator='Ctrl+O')
        file_menu.add_command(label='儲存目前文件', command=self.save_current, accelerator='Ctrl+S')
        file_menu.add_command(label='關閉目前分頁', command=self.close_current_tab, accelerator='Ctrl+W')
        file_menu.add_separator()
        file_menu.add_command(label='開啟 PDF／Office 文件…', command=self.pick_files)
        bar.add_cascade(label='檔案', menu=file_menu)
        edit = tk.Menu(bar, tearoff=False, postcommand=self._update_main_menus)
        edit.add_command(label='編輯 PDF…', command=self.open_pdf_editor)
        edit.add_command(label='復原', command=lambda:self._editor_history('undo'))
        edit.add_command(label='重做', command=lambda:self._editor_history('redo'))
        bar.add_cascade(label='編輯', menu=edit)
        view = tk.Menu(bar, tearoff=False)
        view.add_command(label='符合視窗', command=self.zoom_fit)
        view.add_command(label='放大', command=lambda:self.change_zoom(1.25))
        view.add_command(label='縮小', command=lambda:self.change_zoom(.8))
        view.add_separator()
        view.add_command(label='左右均分比較預覽…', command=self.toggle_split_compare)
        bar.add_cascade(label='檢視', menu=view)
        tools = tk.Menu(bar, tearoff=False)
        tools.add_command(label='整理 PDF 頁面…', command=self.open_page_transfer)
        bar.add_cascade(label='工具', menu=tools)
        settings = tk.Menu(bar, tearoff=False)
        settings.add_command(label='開啟設定…', command=lambda:self.show_settings('簽名'))
        settings.add_separator()
        plugins = tk.Menu(settings, tearoff=False)
        plugins.add_command(label='管理外掛…', command=lambda:self.show_settings('外掛'))
        plugins.add_command(label='安裝外掛（ZIP）…', command=lambda:self._install_plugin_dialog('zip'))
        plugins.add_command(label='安裝外掛（資料夾）…', command=lambda:self._install_plugin_dialog('folder'))
        settings.add_cascade(label='外掛', menu=plugins,
                             state='normal' if self.plugins_enabled else 'disabled')
        bar.add_cascade(label='設定', menu=settings)
        self._main_settings_menu = settings
        self._main_plugin_menu = plugins
        self.root.config(menu=bar)
        self.root.bind('<Control-o>', lambda _e:self._open_current_context())
        self._main_menus = (bar, file_menu, edit, view, tools)

    def _update_main_menus(self):
        if not hasattr(self, '_main_menus'): return
        _, file_menu, edit, _, _ = self._main_menus
        selected = self.tabs.select()
        pdf_selected = any(str(item['tab']) == selected for item in self.files.values())
        editing = self._pdf_editor is not None
        actions = self._plugin_file_actions()
        file_menu.entryconfigure(2, state='normal' if pdf_selected or 'save' in actions else 'disabled')
        file_menu.entryconfigure(3, state='normal' if selected else 'disabled')
        edit.entryconfigure(0, state='normal' if pdf_selected and not editing else 'disabled')
        for index in (1, 2): edit.entryconfigure(index, state='normal' if editing else 'disabled')

    def _editor_history(self, action):
        if self._pdf_editor is not None:
            return getattr(self._pdf_editor, action)()

    def _active_plugin_state(self):
        rib_id = getattr(self, '_active_ribbon_plugin_id', None)
        if rib_id:
            state = self._ribbon_plugin_instances.get(rib_id)
            if state is not None and state['frame'].winfo_exists():
                return state
        return self._plugin_tabs.get(self.tabs.select())

    def _plugin_file_actions(self):
        state = self._active_plugin_state()
        if not state: return {}
        try:
            provider = getattr(state['instance'], 'host_file_actions', None)
            actions = provider() if callable(provider) else {}
            if not isinstance(actions, dict): return {}
            return {key:value for key,value in actions.items()
                    if key in ('open', 'save') and callable(value)}
        except Exception:
            logging.exception('Plugin file action discovery failed: %s', state['id'])
            return {}

    def _open_current_context(self):
        action = self._plugin_file_actions().get('open')
        return action() if action else self.pick_files()

    def _sync_context_toolbar(self):
        selected = self.tabs.select()
        pdf = any(str(item['tab']) == selected for item in self.files.values())
        office = any(str(item['tab']) == selected for item in self.office_files.values())
        active_plugin = self._active_plugin_state()
        actions = self._plugin_file_actions()
        if active_plugin is not None:
            self._quick_open_button.configure(state='normal' if 'open' in actions else 'disabled')
            self._quick_save_button.configure(state='normal' if 'save' in actions else 'disabled')
            self._quick_edit_button.configure(state='disabled')
            self._quick_sign_button.configure(state='disabled')
        else:
            self._quick_open_button.configure(state='normal')
            self._quick_save_button.configure(state='normal' if pdf or 'save' in actions else 'disabled')
            self._quick_edit_button.configure(state='normal' if pdf else 'disabled')
            self._quick_sign_button.configure(state='normal' if pdf or office else 'disabled')

    def _new_blank_pdf(self):
        if self._pdf_editor is not None:
            messagebox.showwarning('新增文件', '請先套用或關閉目前的 PDF 編輯。', parent=self.root)
            return False
        fd, path = tempfile.mkstemp(prefix='new_', suffix='.pdf', dir=self.editor_cache.name)
        os.close(fd)
        try:
            with _pdf_engine().open() as doc:
                doc.new_page(width=595, height=842)
                doc.save(path)
            if not self.add_file(path): return False
            item = self.files[path]
            item.update(unsigned_edit_document=True, saved=False, display_name='未命名.pdf',
                        origin_path=str(Path.home() / 'Documents' / '未命名.pdf'),
                        suggested_save_name='未命名.pdf', signature_status='edited')
            self.tabs.tab(item['tab'], text=self._tab_caption('未命名.pdf', 'edited'))
            return True
        except Exception as exc:
            messagebox.showerror('新增文件失敗', str(exc), parent=self.root)
            return False

    def _category_menu(self, parent, label, icon_name, tip, icon_only=False):
        img = ImageTk.PhotoImage(toolbar_icon(icon_name,self._toolbar_metrics()['icon']),master=self.root)
        self._icon_images[f'menu:{label}:{len(self._icon_images)}'] = img
        # The three scenario groups remain explicit at a glance; users should
        # not have to identify a task category from artwork alone.
        button = ttk.Menubutton(parent, text='' if icon_only else label, image=img, compound='left',
                                width=2 if icon_only else min(12, max(4, len(label)*2)),
                                cursor='hand2',
                                style='PDFQuickSign.Category.TMenubutton')
        button.pack(side='left', padx=2)
        menu = tk.Menu(button, tearoff=False, font=('Microsoft JhengHei UI', 10),
                       background='#304965', foreground='#F5F8FF', activebackground='#4774AA',
                       activeforeground='#FFFFFF', borderwidth=1, relief='solid')
        button.configure(menu=menu)
        self._toolbar_icon_widgets.append((button,icon_name,'menu'))
        self._responsive_toolbar_meta[button] = {
            'kind': 'menu',
            'label': '' if icon_only else label,
            'icon_only': bool(icon_only),
            'collapsible': not icon_only,
            'full_width': 2 if icon_only else min(12, max(4, len(label)*2)),
        }
        self._menu_refs.append((button, menu))
        self._tooltips.append(HoverTip(button, tip))
        return menu

    def _toolbar_metrics(self):
        return {
            '小':dict(icon=18,font=9,pad=2,height=32,ribbon_height=62),
            '標準':dict(icon=21,font=10,pad=3,height=36,ribbon_height=68),
            '大':dict(icon=24,font=11,pad=4,height=42,ribbon_height=76),
        }.get(self.toolbar_size_choice.get(),
              dict(icon=21,font=10,pad=3,height=36,ribbon_height=68))

    def _apply_toolbar_size(self,event=None):
        metrics=self._toolbar_metrics()
        for number,(widget,icon_name,kind) in enumerate(self._toolbar_icon_widgets):
            try:
                image=ImageTk.PhotoImage(toolbar_icon(icon_name,metrics['icon']),master=self.root)
                self._icon_images[f'resize:{number}:{icon_name}']=image
                widget.configure(image=image)
            except tk.TclError:
                pass
        self._configure_theme()
        self._sync_toolbar_group_colors()
        self._responsive_toolbar_density = None
        if hasattr(self,'_main_toolbar'):
            self.root.after_idle(self._update_toolbar_overflow)
        self.setting_changed('toolbar_size')

    def _apply_responsive_toolbar_density(self, avail_width):
        if avail_width <= 1:
            return
        if avail_width >= 1240:
            density = 'wide'
        elif avail_width >= 1020:
            density = 'medium'
        else:
            density = 'compact'
        if density == self._responsive_toolbar_density:
            return
        self._responsive_toolbar_density = density
        base = self._toolbar_metrics()
        if density == 'wide':
            pad, font_sz, tab_padx, tab_font, combo_w, show_text = (
                base['pad'], base['font'], 12, base['font'], 9, True)
        elif density == 'medium':
            pad, font_sz, tab_padx, tab_font, combo_w, show_text = (
                max(1, base['pad'] - 1), max(8, base['font'] - 1), 8, max(8, base['font'] - 1), 8, True)
        else:
            pad, font_sz, tab_padx, tab_font, combo_w, show_text = (
                1, max(8, base['font'] - 1), 6, max(8, base['font'] - 1), 7, False)
        style = ttk.Style(self.root)
        for style_name in ('PDFQuickSign.Icon.TButton', 'PDFQuickSign.ToolbarPrimary.TButton',
                           'PDFQuickSign.Category.TMenubutton'):
            style.configure(style_name, padding=(pad, pad),
                            font=('Microsoft JhengHei UI', font_sz, 'bold'))
        style.configure('PDFQuickSign.Toolbar.TCombobox', padding=(max(2, pad + 1), pad + 1),
                        font=('Microsoft JhengHei UI', font_sz))
        style.configure('PDFQuickSign.Toolbar.TEntry', padding=(max(2, pad + 1), pad + 1),
                        font=('Microsoft JhengHei UI', font_sz))
        for grp_btn in getattr(self, '_toolbar_group_buttons', {}).values():
            try:
                if grp_btn.winfo_exists():
                    grp_btn.configure(padx=tab_padx, font=('Microsoft JhengHei UI', tab_font))
            except tk.TclError:
                pass
        if hasattr(self, 'profile_combo') and self.profile_combo.winfo_exists():
            try:
                self.profile_combo.configure(width=combo_w)
            except tk.TclError:
                pass
        for widget, meta in list(self._responsive_toolbar_meta.items()):
            try:
                if not widget.winfo_exists():
                    self._responsive_toolbar_meta.pop(widget, None)
                    continue
                if meta.get('collapsible'):
                    if meta['kind'] == 'menu':
                        widget.configure(
                            text=meta['label'] if show_text else '',
                            width=meta['full_width'] if show_text else 2)
                    else:
                        widget.configure(text=meta['label'] if show_text else '')
            except tk.TclError:
                pass

    def _scroll_toolbar(self,direction):
        if hasattr(self,'_toolbar_canvas'):
            self._toolbar_canvas.xview_scroll(int(direction)*4,'units')

    def _update_toolbar_overflow(self,event=None):
        if not hasattr(self,'_toolbar_canvas'):return
        available=max(1,self._toolbar_canvas.winfo_width())
        if available > 1 and self._pdf_editor is None:
            self._apply_responsive_toolbar_density(available)
        self._signing_toolbar_content.update_idletasks()
        required=self._signing_toolbar_content.winfo_reqwidth()
        if self._pdf_editor is None:
            fixed_h = max(self._toolbar_metrics()['ribbon_height'],
                          self._signing_toolbar_content.winfo_reqheight())
            # Only grow if needed, never shrink/jitter on tab switches
            cur_h = int(float(self._toolbar_canvas.cget('height') or 0))
            target_h = max(cur_h, fixed_h)
            self._toolbar_canvas.configure(height=target_h, scrollregion=(0, 0, required, target_h))
        else:
            req_h = max(26, self._toolbar_tab_strip.winfo_reqheight())
            self._toolbar_canvas.configure(height=req_h, scrollregion=(0, 0, required, req_h))
        overflow=required>available+2
        if overflow:
            self._toolbar_left.grid(row=0,column=0,sticky='ns',padx=(0,3))
            self._toolbar_right.grid(row=0,column=2,sticky='ns',padx=(3,0))
        else:
            self._toolbar_left.grid_remove();self._toolbar_right.grid_remove()
            self._toolbar_canvas.xview_moveto(0)

    def _hide_ribbon_plugin_workspaces(self):
        self._active_ribbon_plugin_id = None
        for state in list(getattr(self, '_ribbon_plugin_instances', {}).values()):
            frame = state.get('frame')
            if frame is not None and frame.winfo_exists():
                frame.place_forget()
        if hasattr(self, '_quick_save_button'):
            self._sync_context_toolbar()

    def _activate_ribbon_plugin(self, name, keep_group=None):
        spec = self._ribbon_plugin_specs.get(name)
        if spec is None:
            return
        self._close_split_compare()
        self._show_document_tool()
        self._show_office_panel()
        self._hide_ribbon_plugin_workspaces()
        state = self._ribbon_plugin_instances.get(spec.id)
        if state is None or not state['frame'].winfo_exists():
            from plugin_host import load_plugin
            from plugin_services import PluginServices
            palette = THEME_PALETTES.get(self.theme_choice.get(), THEME_PALETTES['清爽藍'])
            current = self.active if self.active in self.files else self._active_office_path
            if current:
                self._plugin_last_document = os.path.abspath(current)
            service = PluginServices(self, spec.id)
            frame = tk.Frame(self._plugin_viewer, bg=palette['panel'])
            # Subtle unified top strip when hosted inside a built-in group so user can return in 1 click
            if keep_group is not None:
                hdr = tk.Frame(frame, bg=palette['toolbar'], pady=3)
                hdr.pack(fill='x')
                tk.Label(hdr, text=f'  {spec.name}', bg=palette['toolbar'], fg=palette['text'],
                         font=('Microsoft JhengHei UI', 10, 'bold')).pack(side='left')
                ttk.Button(hdr, text='← 返回文件', command=self._hide_ribbon_plugin_workspaces,
                           style='PDFQuickSign.Secondary.TButton').pack(side='right', padx=8)
            content_host = tk.Frame(frame, bg=palette['panel'])
            content_host.pack(fill='both', expand=True)
            try:
                instance = load_plugin(spec, service, content_host)
            except Exception as exc:
                service.close()
                if frame.winfo_exists():
                    frame.destroy()
                messagebox.showerror('功能模組無法開啟', str(exc), parent=self.root)
                return
            if getattr(instance, 'command_only', False):
                try:
                    run_fn = getattr(instance, 'run', None)
                    if callable(run_fn):
                        run_fn()
                finally:
                    close_fn = getattr(instance, 'close', None)
                    if callable(close_fn):
                        try: close_fn()
                        except Exception: pass
                    service.close()
                    if frame.winfo_exists():
                        frame.destroy()
                return
            state = {'id': spec.id, 'spec': spec, 'frame': frame,
                     'instance': instance, 'service': service}
            self._ribbon_plugin_instances[spec.id] = state
            # Populate the ribbon bar with the plugin's native actions if provided
            if hasattr(instance, 'set_ribbon_hosted'):
                try:
                    instance.set_ribbon_hosted(True)
                except Exception:
                    pass
            actions_fn = getattr(instance, 'ribbon_actions', None)
            plugin_bar = self._toolbar_groups.get(name)
            if callable(actions_fn) and plugin_bar is not None and plugin_bar.winfo_exists():
                for child in list(plugin_bar.winfo_children()):
                    self._responsive_toolbar_meta.pop(child, None)
                    self._toolbar_icon_widgets[:] = [x for x in self._toolbar_icon_widgets if x[0] is not child]
                    child.destroy()
                self._toolbar_divider(plugin_bar)
                for lbl, icon_key, tip, handler in actions_fn():
                    self._icon_button(plugin_bar, icon_key, handler, tip, label=lbl)
        if keep_group is None and name in self._toolbar_groups:
            self._toggle_toolbar_group(name)
        self._active_ribbon_plugin_id = spec.id
        state['frame'].place(relx=0, rely=0, relwidth=1, relheight=1)
        state['frame'].lift()
        self._sync_context_toolbar()
        self.status.config(text=f'{spec.name}：已開啟（工具列開啟／儲存已切換為此外掛功能）。')

    def _activate_toolbar_tab(self, name):
        """Switch only the toolbar context; the document tab/canvas stays put."""
        if name == 'PDF 編輯':
            self._hide_ribbon_plugin_workspaces()
            self._close_split_compare()
            return self.open_pdf_editor()
        if self._pdf_editor is not None:
            # Closing may ask about pending edits. _on_pdf_editor_exit applies
            # the requested ribbon tab only after the editor really closes.
            self._toolbar_group_after_editor = name
            if not self._pdf_editor.close():
                self._toolbar_group_after_editor = None
            return
        if name in getattr(self, '_ribbon_plugin_specs', {}):
            return self._activate_ribbon_plugin(name)
        self._hide_ribbon_plugin_workspaces()
        self._toggle_toolbar_group(name)

    def _choose_profile(self, name):
        if name in self.profiles:
            self._apply_profile(name)
            self._placement_armed = True
            self._set_active_placement_tool(self.stamp_kind.get())
            if hasattr(self, 'canvas'):
                self.canvas.configure(cursor='crosshair')
            self.status.config(text='放置簽名模式：點選 PDF 放置簽名。')
            self.setting_changed('profile_switch')

    def _clear_placement_preview(self):
        if hasattr(self, 'canvas') and self.canvas.winfo_exists():
            try:
                self.canvas.delete('placement-preview')
            except tk.TclError:
                pass

    def _choose_visual_preset(self, profile_name, kind='image'):
        if profile_name in self.profiles and profile_name != self.profile_choice.get():
            self._apply_profile(profile_name)
        self._choose_stamp_tool(kind)

    def _toggle_selected_stamp_date(self):
        if not self.active or self.active not in self.files:
            return
        item = self.files[self.active]
        page = item['page']
        idx = self._selected_index(item, page)
        if idx is None:
            return
        stamp = self._stamps(item, page)[idx]
        spec = self._stamp_profile(stamp)
        new_val = not bool(spec.get('date_enabled', True))
        stamp['date_enabled'] = new_val
        self._applying_profile = True
        try:
            self.date_enabled.set(new_val)
        finally:
            self._applying_profile = False
        item['saved'] = False
        self.render()
        if any(item['positions'].values()):
            self._schedule_autosave(self.active)

    def _edit_selected_stamp_text(self):
        if not self.active or self.active not in self.files:
            return
        item = self.files[self.active]
        page = item['page']
        idx = self._selected_index(item, page)
        if idx is None:
            return
        stamp = self._stamps(item, page)[idx]
        spec = self._stamp_profile(stamp)
        current = str(spec.get('stamp_text', ''))
        updated = simpledialog.askstring(
            '修改印章文字', '輸入新的印章文字（可用換行或空白分隔）：',
            initialvalue=current, parent=self.root)
        if updated is None:
            return
        updated = updated.strip()[:80]
        stamp['stamp_text'] = updated
        self._applying_profile = True
        try:
            self.stamp_text.set(updated)
        finally:
            self._applying_profile = False
        item['saved'] = False
        self.render()
        if any(item['positions'].values()):
            self._schedule_autosave(self.active)

    def _choose_stamp_tool(self, kind):
        label = self._stamp_kind_labels().get(kind)
        if label is None:
            return
        self._hide_ribbon_plugin_workspaces()
        self._close_split_compare()
        if self.mode.get() == 'date':
            self.adjust_date.set(False)
            self.mode.set('signature')
        self.stamp_kind_label.set(label)
        self._change_stamp_kind()
        if kind in ('image', 'hybrid') and self._profile_image(self.profile_choice.get()) is None:
            self.status.config(text='尚未設定簽名 PNG 圖片，請先選擇簽名圖片。')
            self.pick_signature()
            if self._profile_image(self.profile_choice.get()) is None:
                self._select_pointer_mode()
                return
        self.signature = self._stamp_image({
            'profile': self.profile_choice.get(),
            'stamp_kind': kind,
            'stamp_text': self.stamp_text.get(),
            'stamp_color': self.stamp_color.get(),
        })
        self._placement_armed = True
        self._set_active_placement_tool(kind)
        if hasattr(self, 'canvas'):
            self.canvas.configure(cursor='crosshair')
            self._clear_placement_preview()
        if not self.active or self.active not in self.files:
            self.status.config(text=f'【{label}】已選取：請先開啟 PDF 文件，再點選頁面放置。')
        else:
            self.status.config(text=f'【{label}】放置模式：移至 PDF 頁面點一下即可放置；放置後可拖曳或縮放。')

    def _set_active_placement_tool(self, kind=None):
        """Make the armed canvas tool visible; pointer mode clears the state."""
        visual_kinds = ('image', 'round', 'round_date', 'rect', 'text', 'hybrid')
        mapping = {
            'stamp': getattr(self, '_stamp_tool_button', None),
            'check': getattr(self, '_check_tool_button', None),
            'cross': getattr(self, '_cross_tool_button', None),
        }
        active_key = 'stamp' if kind in visual_kinds else kind
        for tool_kind, button in mapping.items():
            if button is not None:
                button.state(['selected'] if active_key == tool_kind else ['!selected'])
        pointer = getattr(self, '_select_tool_button', None)
        if pointer is not None:
            pointer.state(['selected'] if kind is None else ['!selected'])

    def _new_stamp_snapshot(self):
        spec = self._profile_spec()
        return {
            'profile': self.profile_choice.get(),
            'width_mm': float(spec['width_mm']),
            'stamp_kind': spec.get('stamp_kind', 'image'),
            'stamp_text': spec.get('stamp_text', ''),
            'stamp_color': spec.get('stamp_color', '#202020'),
            'signature_path': spec.get('signature_path', ''),
            'rotation': int(spec.get('rotation', 0)),
            'date_enabled': bool(spec.get('date_enabled', True)),
            'date_auto': bool(spec.get('date_auto', True)),
            'date_value': str(spec.get('date_value', '')),
            'date_font_size': int(spec.get('date_font_size', 12)),
            'date_dx': float(spec.get('date_dx', 0.0)),
            'date_dy': float(spec.get('date_dy', 0.0)),
        }

    def _select_pointer_mode(self):
        self._placement_armed = False
        self._set_active_placement_tool(None)
        self._clear_placement_preview()
        if hasattr(self, 'canvas'):
            self.canvas.configure(cursor='arrow')
        self.status.config(text='選取模式：可點選／拖曳既有簽名，或按住空白處平移頁面。')

    def toggle_settings(self):
        if self._settings_open: self.hide_settings()
        else: self.show_settings('簽名')

    def _sync_compact_toolbar(self):
        compact = self.compact_mode.get()
        for button in self._advanced_toolbar_buttons:
            if compact:
                button.pack_forget()
            elif not button.winfo_manager():
                button.pack(side='left', padx=2)

    def _toggle_compact_toolbar(self):
        self._sync_compact_toolbar()
        self.setting_changed('compact_mode')

    def _on_settings_tab_changed(self, event=None):
        if (not self.plugins_enabled or getattr(self, '_refreshing_plugin_settings', False)
                or not hasattr(self, '_settings_tab_hosts')
                or not hasattr(self, '_plugin_settings_list')):
            return
        plugin_host = self._settings_tab_hosts.get('外掛')
        if plugin_host is not None and self.settings_tabs.select() == str(plugin_host):
            self._refresh_plugin_settings()

    def _select_settings_group(self, group):
        if group not in self._settings_groups:
            return
        self.settings_group.set(group)
        prev = getattr(self, '_refreshing_plugin_settings', False)
        self._refreshing_plugin_settings = True
        try:
            for name, host in self._settings_tab_hosts.items():
                if name in self._settings_groups[group]:
                    self.settings_tabs.add(host, text=name)
                elif str(host) in self.settings_tabs.tabs():
                    self.settings_tabs.hide(host)
            self.settings_tabs.select(self._settings_tab_hosts[self._settings_groups[group][0]])
        finally:
            self._refreshing_plugin_settings = prev
        if (self.plugins_enabled and hasattr(self, '_plugin_category_panels')
                and hasattr(self, 'tabs')):
            self._refresh_plugin_settings()

    def _refresh_plugin_settings(self):
        if not self.plugins_enabled:
            panel = self._plugin_settings_list
            for child in panel.winfo_children():
                child.destroy()
            ttk.Label(panel, text='本次以 --no-plugins 啟動，未載入或掃描外掛。',
                      wraplength=250).pack(anchor='w', pady=4)
            self._plugin_cards = {}
            return
        from plugin_host import CORE_PROVIDERS, discover_plugins, missing_plugin_modules, validate_setting_value, plugin_toolbar_preferences, plugin_entry_diagnostics, plugin_folders_without_manifest
        from plugin_services import PluginServices
        panel = self._plugin_settings_list
        self._plugin_setting_forms = {}
        self._plugin_toolbar_vars = {}
        self._plugin_secret_status = {}
        self._plugin_job_controls = {}
        self._plugin_cards = {}
        for child in panel.winfo_children():
            child.destroy()
        for category_panel in self._plugin_category_panels.values():
            for child in category_panel.winfo_children():
                child.destroy()
        root = self._plugin_root()
        ttk.Label(panel, text='位置：' + str(root), wraplength=250).pack(anchor='w', pady=2)
        try:
            specs, errors = discover_plugins(root)
            specs = [s for s in specs if s.id not in getattr(self, '_removed_plugin_ids', ())]
            missing_manifests = plugin_folders_without_manifest(root)
        except OSError as exc:
            ttk.Label(panel, text='無法讀取外掛資料夾：' + str(exc), wraplength=250).pack(anchor='w')
            return
        disabled = self._disabled_plugin_ids()
        try:
            toolbar_prefs = plugin_toolbar_preferences()
        except (OSError, ValueError):
            toolbar_prefs = None
            ttk.Label(panel, text='外掛工具列設定無法讀取，暫時使用預設配置；請先備份並檢查設定檔。', wraplength=250).pack(anchor='w')
        selected = self._plugin_toolbar_selection(specs, disabled, toolbar_prefs)
        ttk.Label(panel, text='外掛工具列：每個群組最多顯示兩個；其餘在「更多」。', wraplength=250).pack(anchor='w', pady=2)
        if disabled is None:
            controller = PluginServices(self, '__host_plugin_control')
            control_path = controller.settings_path()
            controller.close()
            ttk.Label(panel, text='外掛啟用狀態無法讀取；為避免誤載入，暫停開啟外掛。請先備份並檢查：\n' + str(control_path), wraplength=250).pack(anchor='w')
        for error in errors:
            ttk.Label(panel, text='描述檔錯誤：' + error, wraplength=250).pack(anchor='w', pady=2)
        for folder_name in missing_manifests:
            ttk.Label(panel, text='未載入「' + folder_name + '」：資料夾根目錄缺少 plugin.json。',
                      wraplength=250).pack(anchor='w', pady=2)
        for spec in specs:
            status = '狀態未知' if disabled is None else ('已停用' if spec.id in disabled else '已啟用')
            if spec.id in CORE_PROVIDERS: status += '／主程式依賴'
            runtime_mode = getattr(getattr(spec, 'runtime', None), 'mode', 'host')
            status += {'host':'／共用環境', 'bundled':'／自帶 runtime',
                       'worker':'／獨立 Worker'}[runtime_mode]
            missing = missing_plugin_modules(spec)
            diagnostics = plugin_entry_diagnostics(spec)
            if missing: status += '／缺少元件'
            if diagnostics: status += '／相容性需檢查'
            card = ttk.Frame(panel); card.pack(fill='x', pady=2)
            body = ttk.Frame(card)
            title = f'{spec.name}  {spec.version}  {status}'
            row = ttk.Frame(card); row.pack(fill='x')
            header = ttk.Button(row, text=('▾ ' if spec.id in self._plugin_expanded_ids else '▸ ') + title, width=12)
            self._plugin_cards[spec.id] = (header, body)
            header.pack(side='left', fill='x', expand=True)
            ttk.Button(row, text='開啟', width=4,
                state='disabled' if disabled is None or spec.id in disabled or missing else 'normal',
                command=lambda item=spec:self._open_plugin(item)).pack(side='left')
            ttk.Button(row, text='啟用' if disabled is not None and spec.id in disabled else '停用', width=4,
                state='disabled' if disabled is None or spec.id in CORE_PROVIDERS else 'normal',
                command=lambda pid=spec.id:self._set_plugin_enabled(pid)).pack(side='left')
            def toggle(pid=spec.id, frame=body, button=header, caption=title):
                if pid in self._plugin_expanded_ids:
                    self._plugin_expanded_ids.discard(pid); frame.pack_forget()
                    button.configure(text='▸ ' + caption)
                else:
                    self._plugin_expanded_ids.add(pid); frame.pack(fill='x', padx=(10, 0))
                    button.configure(text='▾ ' + caption)
            header.configure(command=toggle)
            if spec.id in self._plugin_expanded_ids: body.pack(fill='x', padx=(10, 0))
            ttk.Label(body, text=title, wraplength=235).pack(anchor='w')
            job_row = ttk.Frame(body); job_row.pack(fill='x')
            job_status = tk.StringVar(master=self.root, value='背景工作：無')
            ttk.Label(job_row, textvariable=job_status).pack(side='left')
            cancel_button = ttk.Button(job_row, text='取消工作', state='disabled',
                                       command=lambda pid=spec.id:self._cancel_plugin_jobs(pid))
            cancel_button.pack(side='right')
            self._plugin_job_controls[spec.id] = (job_status, cancel_button)
            if missing:
                ttk.Label(body, text='缺少相依元件：' + '、'.join(missing), wraplength=235).pack(anchor='w')
            for diagnostic in diagnostics:
                ttk.Label(body, text='相容性提示：' + diagnostic, wraplength=235).pack(anchor='w')
            for command in spec.commands:
                dependencies = self._missing_plugin_services(command)
                if dependencies:
                    ttk.Label(body, text='「' + command.label + '」等待服務：' + '、'.join(dependencies), wraplength=235).pack(anchor='w')
                    for provider in sorted({provider for _, provider in self._missing_plugin_service_pairs(command)}):
                        title, available = self._service_provider_display(specs, provider, disabled)
                        caption = '開啟提供者：' + title
                        ttk.Button(body, text=caption, state='normal' if available else 'disabled',
                                   command=lambda pid=provider:self._open_service_provider(pid)).pack(anchor='w', pady=(0, 2))
            if spec.id not in CORE_PROVIDERS:
                ttk.Button(body, text='移除並保留備份',
                    command=lambda pid=spec.id:self._remove_plugin_dialog(pid)).pack(anchor='w', pady=(0, 3))
            for command in spec.commands:
                if 'toolbar' not in command.surfaces: continue
                key = (spec.id, command.id)
                var = tk.BooleanVar(master=self.root, value=key in selected)
                self._plugin_toolbar_vars[key] = var
                ttk.Checkbutton(body, text='顯示在工具列：' + command.label, variable=var,
                    state='normal' if toolbar_prefs is not None and disabled is not None and spec.id not in disabled and not missing else 'disabled',
                    command=lambda pid=spec.id, cid=command.id, choice=var:
                        self._set_plugin_toolbar_preference(pid, cid, choice.get())).pack(anchor='w')
            if not spec.settings: continue
            categories = {'plugins':'外掛', 'signature':'簽名', 'date':'日期', 'output':'輸出',
                          'appearance':'外觀', 'ai':'AI API', 'outlook':'Outlook'}
            locations = tuple(dict.fromkeys(field.category for field in spec.settings))
            setting_panels = [self._plugin_category_panels.get(location, body) for location in locations]
            ttk.Label(body, text='設定位置：' + '、'.join(categories[location] for location in locations),
                      wraplength=250).pack(anchor='w')
            service = PluginServices(self, spec.id)
            try:
                saved = service.read_settings()
                for field in spec.settings:
                    if field.key in saved:
                        if field.kind == 'secret':
                            raise ValueError('機密欄位仍存在一般設定檔；請先備份並安全移除明文。')
                        validate_setting_value(field, saved[field.key])
            except (OSError, ValueError) as exc:
                for setting_panel in setting_panels:
                    ttk.Label(setting_panel, text=spec.name + '：無法讀取設定：' + str(exc), wraplength=250).pack(anchor='w')
                continue
            finally:
                service.close()
            draft = self._plugin_settings_drafts.get(spec.id)
            if draft and draft['schema'] != spec.settings:
                for setting_panel in setting_panels:
                    ttk.Label(setting_panel, text=spec.name + '：外掛設定格式已變更；原草稿無法套用。', wraplength=250).pack(anchor='w')
                    ttk.Button(setting_panel, text='放棄草稿並重新載入',
                               command=lambda pid=spec.id:self._discard_plugin_settings_draft(pid)).pack(anchor='w')
                continue
            if not draft:
                self._plugin_settings_baselines[spec.id] = {
                    field.key:(field.key in saved, saved.get(field.key)) for field in spec.settings if field.kind != 'secret'}
            values = draft['values'] if draft else saved
            boxes = {}
            variables = {}
            for field in spec.settings:
                if field.category not in boxes:
                    setting_panel = self._plugin_category_panels.get(field.category, body)
                    box = ttk.LabelFrame(setting_panel, text=spec.name, padding=5)
                    box.pack(fill='x', pady=3)
                    boxes[field.category] = box
                box = boxes[field.category]
                if field.kind == 'secret':
                    ttk.Label(box, text=field.label + '（機密）', wraplength=230).pack(anchor='w')
                    entry_key = (spec.id, field.key)
                    var = self._plugin_secret_entries.get(entry_key)
                    if var is None:
                        var = tk.StringVar(master=self.root)
                        self._plugin_secret_entries[entry_key] = var
                    ttk.Entry(box, textvariable=var, show='●').pack(fill='x', pady=(0, 2))
                    status = tk.StringVar(master=self.root, value='檢查中')
                    self._plugin_secret_status[entry_key] = status
                    ttk.Label(box, textvariable=status, wraplength=230).pack(anchor='w')
                    row = ttk.Frame(box); row.pack(fill='x')
                    ttk.Button(row, text='儲存機密', command=lambda pid=spec.id, key=field.key:self._save_plugin_secret(pid, key)).pack(side='left', padx=1)
                    ttk.Button(row, text='刪除機密', command=lambda pid=spec.id, key=field.key:self._delete_plugin_secret(pid, key)).pack(side='left', padx=1)
                    self._update_plugin_secret_status(spec.id, field.key)
                    continue
                value = values.get(field.key, field.default)
                if field.kind == 'boolean':
                    var = tk.BooleanVar(master=self.root, value=value if type(value) is bool else field.default)
                    ttk.Checkbutton(box, text=field.label, variable=var).pack(anchor='w')
                else:
                    ttk.Label(box, text=field.label, wraplength=230).pack(anchor='w')
                    var = tk.StringVar(master=self.root, value=str(value))
                    widget = (ttk.Combobox(box, textvariable=var, values=field.options, state='readonly')
                              if field.kind == 'choice' else ttk.Entry(box, textvariable=var))
                    widget.pack(fill='x', pady=(0, 3))
                variables[field.key] = var
            def mark_dirty(*_args, selected=spec, fields=variables):
                old = self._plugin_settings_drafts.get(selected.id)
                baseline = old['baseline'] if old else dict(self._plugin_settings_baselines[selected.id])
                self._plugin_settings_drafts[selected.id] = {
                    'schema': selected.settings, 'baseline':baseline,
                    'values': {key:var.get() for key,var in fields.items()}}
            for var in variables.values(): var.trace_add('write', mark_dirty)
            self._plugin_setting_forms[spec.id] = variables
            if variables:
                for category, box in boxes.items():
                    if not any(field.category == category and field.kind != 'secret' for field in spec.settings):
                        continue
                    ttk.Button(box, text='儲存此外掛所有設定', command=lambda pid=spec.id:self._save_plugin_settings_draft(pid)).pack(anchor='w', pady=3)
                    ttk.Button(box, text='放棄草稿並重新載入', command=lambda pid=spec.id:self._discard_plugin_settings_draft(pid)).pack(anchor='w')
        if not specs:
            ttk.Label(panel, text='沒有可用的外掛').pack(anchor='w')
        for child in panel.winfo_children():
            self._bind_settings_wheel_tree(child, self._settings_canvases['外掛'])
        for category, category_panel in self._plugin_category_panels.items():
            for child in category_panel.winfo_children():
                self._bind_settings_wheel_tree(child, self._settings_canvases[{'signature':'簽名', 'date':'日期', 'output':'輸出', 'appearance':'外觀', 'ai':'AI API', 'outlook':'Outlook'}[category]])
        self._plugin_watch_signature = self._plugin_inventory_signature()
        self._plugin_watch_candidate = None
        self._refresh_plugin_toolbar()

    @staticmethod
    def _disabled_plugin_ids():
        from plugin_host import disabled_plugins
        try:
            return disabled_plugins()
        except (OSError, ValueError) as exc:
            logging.error('Cannot read plugin activation state: %s', exc)
            return None

    def _set_plugin_enabled(self, plugin_id):
        from plugin_host import CORE_PROVIDERS, discover_plugins, set_plugin_enabled
        from plugin_services import plugin_workers_active
        disabled = self._disabled_plugin_ids()
        if disabled is None:
            messagebox.showerror('外掛狀態', '無法讀取外掛啟用狀態，請先修復設定檔。', parent=self.root)
            return False
        specs, _ = discover_plugins(self._plugin_root())
        if not any(spec.id == plugin_id for spec in specs):
            messagebox.showwarning('外掛狀態', '找不到此外掛，請重新整理。', parent=self.root)
            return False
        if plugin_id in CORE_PROVIDERS:
            messagebox.showwarning('外掛狀態', '此提供者仍由主程式核心使用，目前不可停用。', parent=self.root)
            return False
        enabled = plugin_id in disabled
        if not enabled and (plugin_id in self._plugin_command_runs or plugin_workers_active(plugin_id) or
                any(state['id'] == plugin_id for state in self._plugin_tabs.values())):
            messagebox.showwarning('外掛使用中', '請先關閉此外掛工作頁或取消背景工作。', parent=self.root)
            return False
        if not enabled and (plugin_id in self._plugin_settings_drafts or any(
                pid == plugin_id and var.get() for (pid, _key), var in self._plugin_secret_entries.items())):
            messagebox.showwarning('外掛設定', '請先儲存或放棄此外掛的設定草稿。', parent=self.root)
            return False
        try:
            set_plugin_enabled(plugin_id, enabled)
        except (OSError, ValueError) as exc:
            messagebox.showerror('外掛狀態', str(exc), parent=self.root)
            return False
        self._refresh_plugin_settings()
        self.status.config(text=f'外掛已{"啟用" if enabled else "停用"}。')
        return True

    def _save_plugin_settings_draft(self, plugin_id):
        from plugin_host import discover_plugins, validate_setting_value
        from plugin_services import PluginServices
        draft = self._plugin_settings_drafts.get(plugin_id)
        if not draft: return True
        try:
            specs, _ = discover_plugins(self._plugin_root())
            specs = [s for s in specs if s.id not in getattr(self, '_removed_plugin_ids', ())]
            spec = next((entry for entry in specs if entry.id == plugin_id), None)
            if not spec or spec.settings != draft['schema']:
                raise ValueError('外掛已移除或設定格式已變更，無法儲存草稿。')
            values = {}
            for field in spec.settings:
                if field.kind == 'secret': continue
                value = draft['values'][field.key]
                if field.kind == 'integer':
                    try: value = int(value)
                    except (TypeError, ValueError): raise ValueError(field.label + ' 必須是整數。')
                values[field.key] = validate_setting_value(field, value)
            service = PluginServices(self, plugin_id)
            try:
                current = service.update_settings(values, draft['baseline'])
            finally:
                service.close()
            self._plugin_settings_drafts.pop(plugin_id, None)
            self._plugin_settings_baselines[plugin_id] = {
                field.key:(field.key in current, current.get(field.key)) for field in spec.settings if field.kind != 'secret'}
            self.status.config(text=f'{spec.name} 設定已儲存。')
            return True
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror('外掛設定未儲存', str(exc), parent=self.root)
            return False

    def _discard_plugin_settings_draft(self, plugin_id):
        if not self._plugin_settings_drafts.get(plugin_id): return
        if not messagebox.askyesno('放棄外掛設定', '放棄未儲存的設定並重新載入？', parent=self.root): return
        self._plugin_settings_drafts.pop(plugin_id, None)
        self._refresh_plugin_settings()

    def _update_plugin_secret_status(self, plugin_id, key):
        from plugin_services import PluginServices
        status = self._plugin_secret_status.get((plugin_id, key))
        if status is None: return
        service = PluginServices(self, plugin_id)
        try:
            status.set('已設定（不回顯）' if service.get_secret(key) is not None else '尚未設定')
        except (RuntimeError, ValueError) as exc:
            status.set(str(exc))
        finally:
            service.close()

    def _save_plugin_secret(self, plugin_id, key):
        from plugin_host import discover_plugins
        from plugin_services import PluginServices
        entry = self._plugin_secret_entries.get((plugin_id, key))
        if entry is None: return False
        service = PluginServices(self, plugin_id)
        try:
            specs, _ = discover_plugins(self._plugin_root())
            spec = next((item for item in specs if item.id == plugin_id), None)
            if not spec or not any(field.key == key and field.kind == 'secret' for field in spec.settings):
                raise ValueError('外掛或機密欄位已變更，請重新整理。')
            service.set_secret(key, entry.get())
            entry.set('')
            self._update_plugin_secret_status(plugin_id, key)
            self.status.config(text='外掛機密已儲存至 Windows 認證管理員。')
            return True
        except (OSError, RuntimeError, ValueError) as exc:
            messagebox.showerror('機密未儲存', str(exc), parent=self.root)
            return False
        finally:
            service.close()

    def _delete_plugin_secret(self, plugin_id, key):
        from plugin_host import discover_plugins
        from plugin_services import PluginServices
        if not messagebox.askyesno('刪除機密', '確定刪除此機密？此操作無法復原。', parent=self.root): return False
        service = PluginServices(self, plugin_id)
        try:
            specs, _ = discover_plugins(self._plugin_root())
            spec = next((item for item in specs if item.id == plugin_id), None)
            if not spec or not any(field.key == key and field.kind == 'secret' for field in spec.settings):
                raise ValueError('外掛或機密欄位已變更，請重新整理。')
            service.delete_secret(key)
            entry = self._plugin_secret_entries.get((plugin_id, key))
            if entry is not None: entry.set('')
            self._update_plugin_secret_status(plugin_id, key)
            self.status.config(text='外掛機密已刪除。')
            return True
        except (OSError, RuntimeError, ValueError) as exc:
            messagebox.showerror('機密未刪除', str(exc), parent=self.root)
            return False
        finally:
            service.close()

    def show_settings(self, tab='簽名'):
        if tab not in self._settings_pages:
            tab = '簽名'
        for group, pages in self._settings_groups.items():
            if tab in pages:
                self._select_settings_group(group)
                break
        self.settings_tabs.select(self._settings_tab_hosts[tab])
        if not self._settings_open:
            self.settings_sidebar.pack(side='right', fill='y', padx=(0, 5), pady=(4, 0))
            self._settings_open = True
        self.root.after_idle(self.render)

    def hide_settings(self):
        if self._settings_open:
            self.settings_sidebar.pack_forget()
            self._settings_open = False
            self.root.after_idle(self.render)

    def _build_settings_pages(self):
        def heading(parent, text):
            ttk.Label(parent, text=text, font=('Microsoft JhengHei UI', 10, 'bold')).pack(
                anchor='w', padx=12, pady=(15, 5))
        def row(parent):
            frame = tk.Frame(parent, bg='#304965')
            frame.pack(fill='x', padx=12, pady=4)
            return frame
        def lab(parent, text):
            tk.Label(parent, text=text, bg='#304965', fg='#F5F8FF',
                     font=('Microsoft JhengHei UI', 9)).pack(side='left', padx=(0, 6))
        def entry(parent, variable, width=8):
            obj=ttk.Entry(parent, textvariable=variable, width=width,
                          style='PDFQuickSign.Dark.TEntry')
            obj.pack(side='left', fill='x', expand=True)
            return obj
        def spin(parent, variable, minimum, maximum, step=1, width=6):
            obj=ttk.Spinbox(parent, from_=minimum, to=maximum, increment=step,
                           width=width, textvariable=variable, command=self.render,
                           style='PDFQuickSign.Dark.TSpinbox')
            obj.pack(side='left', padx=2)
            return obj
        def btn(parent, text, action, style='PDFQuickSign.Secondary.TButton'):
            widget=ttk.Button(parent, text=text, command=action, style=style)
            widget.pack(side='left', padx=2)
            return widget

        # Signature profile, file, direction and size all in one logical group.
        panel = self._settings_pages['簽名']
        heading(panel, '簽名 Profile')
        r=row(panel); lab(r, '目前')
        tk.Label(r, textvariable=self.profile_choice, bg='#304965', fg='#9CC7FF',
                 font=('Microsoft JhengHei UI', 10, 'bold')).pack(side='left')
        r=row(panel)
        self.profile_add_btn = btn(r, '＋ 新增 Profile', self.add_profile)
        self.profile_del_btn = btn(r, '－ 刪除', self.delete_profile, 'PDFQuickSign.Danger.TButton')
        heading(panel, '簽章樣式')
        r=row(panel); lab(r, '類型')
        self.stamp_kind_combo = ttk.Combobox(
            r, textvariable=self.stamp_kind_label,
            values=tuple(self._stamp_kind_labels().values()),
            state='readonly', width=19, style='PDFQuickSign.Dark.TCombobox')
        self.stamp_kind_combo.pack(side='left', fill='x', expand=True)
        self.stamp_kind_label.set(self._stamp_kind_labels().get(self.stamp_kind.get(),'圖片簽名'))
        self.stamp_kind_combo.bind('<<ComboboxSelected>>', self._change_stamp_kind)
        r=row(panel); lab(r, '自訂文字'); entry(r,self.stamp_text,20)
        r=row(panel); lab(r, '文字與章色'); entry(r,self.stamp_color,9)
        self.stamp_color_preview = tk.Label(r, width=3, relief='solid', borderwidth=1,
                                            bg=self._stamp_ink({'stamp_color':self.stamp_color.get()}))
        self.stamp_color_preview.pack(side='left', padx=(5,3), ipady=7)
        btn(r, '選色…', self.pick_stamp_color)
        self.stamp_color.trace_add('write', self._refresh_stamp_color_preview)
        ttk.Label(panel, text='支援圖片／純文字／圖文混合／長方形原子章／圓形章／圓形日期章。',
                  wraplength=280).pack(anchor='w',padx=12,pady=4)
        heading(panel, '圖片及方向')
        r=row(panel)
        self.signature_picker = btn(r, '📂 選擇簽名 PNG', self.pick_signature, 'PDFQuickSign.Sign.TButton')
        self._tooltips.append(HoverTip(self.signature_picker, '設定目前 Profile 的簽名圖片路徑'))
        r=row(panel); lab(r, '方向')
        self.signature_rotation = tk.IntVar(value=int(self._profile_spec()['rotation']))
        self.rotation_combo = ttk.Combobox(r, state='readonly', width=13,
                     values=('原方向', '順時針 90°', '逆時針 90°', '180°'),
                     style='PDFQuickSign.Dark.TCombobox')
        self.rotation_combo.pack(side='left', fill='x', expand=True)
        self.rotation_combo.bind('<<ComboboxSelected>>', self._on_rotation_change)
        self._update_rotation_combo()
        r=row(panel); lab(r, '整組簽章寬度')
        spin(r, self.width_mm, 10, 120, 2); lab(r, 'mm')
        heading(panel, '簽名操作')
        r=row(panel)
        btn(r, '刪除選取', self.delete_selected, 'PDFQuickSign.Danger.TButton')
        btn(r, '清除此頁', self.clear_page, 'PDFQuickSign.Danger.TButton')
        ttk.Label(panel, text='點選簽名後，拖曳右下角藍色方塊調整整組大小（日期同步縮放）。\n新尺寸自動記入目前 Profile，下一筆插入沿用；既有其他簽名不變。',
                  wraplength=270).pack(anchor='w', padx=12, pady=(4, 2))
        ttk.Label(panel, text='切換 Profile 後，不會改變其他 Profile 的簽名。',
                  wraplength=270).pack(anchor='w', padx=12, pady=9)

        panel=self._settings_pages['日期']
        heading(panel, '日期位置（各 Profile／簽章類型獨立記憶）')
        r=row(panel); lab(r, '編輯 Profile')
        self.date_profile_combo = ttk.Combobox(
            r, textvariable=self.profile_choice, values=tuple(self.profiles),
            state='readonly', width=13, style='PDFQuickSign.Dark.TCombobox')
        self.date_profile_combo.pack(side='left', fill='x', expand=True)
        self.date_profile_combo.bind('<<ComboboxSelected>>', self._on_profile_select)
        self._tooltips.append(HoverTip(self.date_profile_combo,
            '先選橫簽或直簽，再調整該 Profile 專屬日期位置；不影響其他 Profile'))
        r=row(panel)
        ttk.Checkbutton(r, text='顯示日期', variable=self.date_enabled,
                        command=self.render, style='PDFQuickSign.Dark.TCheckbutton').pack(side='left')
        r=row(panel)
        ttk.Checkbutton(r, text='自動使用今天日期', variable=self.date_auto,
                        style='PDFQuickSign.Dark.TCheckbutton').pack(side='left')
        r=row(panel); lab(r, '日期內容'); entry(r,self.date_value,14)
        r=row(panel); lab(r, '字級'); spin(r,self.date_font_size,7,36); lab(r,'pt')
        heading(panel, '相對簽章位置（基準 pt，縮放時等比例）')
        r=row(panel); lab(r,'X'); spin(r,self.date_dx,-300,300)
        lab(r,'Y'); spin(r,self.date_dy,-300,300)
        self._tooltips.append(HoverTip(r,
            'X：向右為正；Y：向下為正。每個 Profile 與簽章類型各自保存'))
        r=row(panel)
        btn(r, '恢復此類型位置／顏色預設', self.reset_stamp_kind_appearance)
        r=row(panel)
        ttk.Checkbutton(r, text='單獨拖曳微調日期', variable=self.adjust_date,
                        command=self._toggle_date_adjustment,
                        style='PDFQuickSign.Dark.TCheckbutton').pack(side='left')

        panel=self._settings_pages['輸出']
        heading(panel, '簽名編輯自動儲存')
        r=row(panel)
        ttk.Checkbutton(r, text='啟用自動儲存', variable=self.autosave_enabled,
                        command=self._on_autosave_setting, style='PDFQuickSign.Dark.TCheckbutton').pack(side='left')
        ttk.Label(panel, text='停用時，請使用儲存功能手動輸出。', wraplength=260).pack(anchor='w', padx=12)
        heading(panel, '輸出 PDF 目錄')
        r=row(panel)
        entry(r,self.output_dir,20).configure(state='readonly',style='PDFQuickSign.Path.TEntry')
        r=row(panel)
        btn(r,'📁 開啟資料夾',self.open_output)
        btn(r,'⚙ 更改位置',self.pick_output)
        heading(panel, '簽名頁清晰度')
        r=row(panel); lab(r,'輸出 DPI')
        ttk.Combobox(r,textvariable=self.export_dpi,values=(150,300,600),width=9,
                     state='readonly',style='PDFQuickSign.Dark.TCombobox').pack(side='left')
        r=row(panel)
        ttk.Checkbutton(r,text='依原始頁面影像自動選擇',variable=self.export_dpi_auto,
                        command=self.save_settings,style='PDFQuickSign.Dark.TCheckbutton').pack(side='left')
        ttk.Label(panel,text='有簽名的頁面會影像化；其他頁保留 PDF 原稿。',
                  wraplength=260).pack(anchor='w',padx=12,pady=9)

        panel=self._settings_pages['外觀']
        heading(panel,'配色主題')
        r=row(panel)
        self.theme_select=ttk.Combobox(r,textvariable=self.theme_choice,
                      values=tuple(THEME_PALETTES),state='readonly',width=16,
                      style='PDFQuickSign.Theme.TCombobox')
        self.theme_select.pack(side='left',fill='x',expand=True)
        self.theme_select.bind('<<ComboboxSelected>>',self._switch_theme)
        heading(panel,'圖示按鈕背景')
        r=row(panel)
        self.icon_surface_select=ttk.Combobox(
            r, textvariable=self.icon_surface_choice,
            values=ICON_SURFACE_OPTIONS, state='readonly', width=18,
            style='PDFQuickSign.Theme.TCombobox')
        self.icon_surface_select.pack(side='left',fill='x',expand=True)
        self.icon_surface_select.bind('<<ComboboxSelected>>',self._switch_theme)
        ttk.Label(panel,text='「自動」會依主題選擇清楚底色；深色模式適合偏好低亮度的使用者。',
                  wraplength=270).pack(anchor='w',padx=12,pady=(3,9))
        heading(panel,'工具列密度')
        r=row(panel);lab(r,'圖示與文字大小')
        self.toolbar_size_select=ttk.Combobox(r,textvariable=self.toolbar_size_choice,
              values=TOOLBAR_SIZE_OPTIONS,state='readonly',width=10,
              style='PDFQuickSign.Theme.TCombobox')
        self.toolbar_size_select.pack(side='left',fill='x',expand=True)
        self.toolbar_size_select.bind('<<ComboboxSelected>>',self._apply_toolbar_size)
        r=row(panel)
        ttk.Checkbutton(r,text='精簡模式：僅顯示常用動作',variable=self.compact_mode,
                        command=self._toggle_compact_toolbar,
                        style='PDFQuickSign.Dark.TCheckbutton').pack(side='left')
        ttk.Label(panel,text='不常用功能可從上方分類選單找到；關閉設定後 PDF 工作區自動放大。',
                  wraplength=270).pack(anchor='w',padx=12,pady=9)
        heading(panel, '診斷記錄')
        ttk.Label(panel, text='主程式 Log 路徑').pack(anchor='w', padx=12, pady=(5, 0))
        self.diagnostic_log_path = tk.StringVar(
            value=str(diagnostic_log_directory() / 'startup.log'))
        log_path = ttk.Entry(panel, textvariable=self.diagnostic_log_path,
                             state='readonly', width=28)
        log_path.pack(fill='x', padx=12, pady=(3, 5))
        r = row(panel)
        btn(r, '開啟 Log 資料夾', self.open_log_folder)

        panel = self._settings_pages['AI API']
        heading(panel, '服務連線設定')
        if has_feature('document_suite'):
            from document_workspace import Workspace
            integration_settings = Workspace()
        else:
            class _EmptyIntegrationSettings:
                settings = {}
                def close(self):
                    pass
            integration_settings = _EmptyIntegrationSettings()
        self._integration_values = {}
        for key, caption in (('ai_url','AI API 位址'), ('ai_model','AI 模型'),
                             ('translation_url','翻譯服務'), ('mermaid_url','Mermaid 服務')):
            ttk.Label(panel, text=caption).pack(anchor='w', padx=12, pady=(7, 0))
            var = tk.StringVar(value=integration_settings.settings.get(key, ''))
            self._integration_values[key] = var
            r = row(panel); entry(r, var, 24)
        self._ocr_engine_labels = {'本機 Tesseract':'local',
            'AI PC MinerU 版面輔助':'mineru', 'AI PC PaddleOCR 版面輔助':'paddle'}
        current_engine = integration_settings.settings.get('ocr_engine', 'local')
        current_label = next((label for label,value in self._ocr_engine_labels.items() if value == current_engine), '本機 Tesseract')
        self._ocr_engine_choice = tk.StringVar(value=current_label)
        ttk.Label(panel, text='OCR 辨識模式').pack(anchor='w', padx=12, pady=(7, 0))
        r = row(panel)
        ttk.Combobox(r, textvariable=self._ocr_engine_choice, state='readonly',
                     values=tuple(self._ocr_engine_labels), width=24).pack(side='left', fill='x', expand=True)
        ttk.Label(panel, text='AI PC 模式會傳送文件頁面影像；AI 負責版面區域，本機 Tesseract 負責文字與細部座標。',
                  wraplength=265, justify='left').pack(anchor='w', padx=12, pady=(4, 6))
        integration_settings.close()
        r = row(panel); btn(r, '儲存連線設定', self._save_integration_settings)

        # Native Classic Outlook COM add-in, per-user install/uninstall; no VBA.
        panel = self._settings_pages['Outlook']
        heading(panel, '傳統 Outlook 整合')
        ttk.Label(panel, text='在 Outlook 郵件中加入「簽署文件」按鈕，支援 PDF、Word、Excel 與 PowerPoint。簽完後由你按傳送。',
                  wraplength=266, justify='left').pack(anchor='w', padx=12, pady=(7, 10))
        self.outlook_integration_state = tk.StringVar(value='正在檢查…')
        ttk.Label(panel, textvariable=self.outlook_integration_state,
                  wraplength=268, justify='left').pack(anchor='w', padx=12, pady=(2, 12))
        r = row(panel)
        btn(r, '↻ 啟用／修復整合', self.enable_outlook_integration, 'PDFQuickSign.Primary.TButton')
        r = row(panel)
        btn(r, '－ 移除整合', self.disable_outlook_integration, 'PDFQuickSign.Danger.TButton')
        r = row(panel)
        btn(r, '重新檢查狀態', self.refresh_outlook_integration)
        r = row(panel)
        btn(r, '查看載入診斷', self.show_outlook_diagnostic)
        ttk.Label(panel, text='整合前請完全關閉 Outlook。安裝會檢查 32／64 位元 COM 元件能否實際啟動，完成後再開啟 Outlook。',
                  wraplength=266, justify='left').pack(anchor='w', padx=12, pady=4)
        ttk.Label(panel, text='只支援 Windows 傳統 Outlook；新 Outlook 需使用 Office 網頁增益集。安裝後請重新啟動 Outlook。不更改 Office 的巨集安全設定。',
                  wraplength=266, justify='left').pack(anchor='w', padx=12, pady=12)
        # Registry/COM probing is not part of first paint.
        if has_feature('outlook'):
            self.root.after(700, self.refresh_outlook_integration)

        # Make every settings tab wheel-scrollable, including when the pointer
        # is over an entry, label or button inside the scrollable frame.
        for name, frame in self._settings_pages.items():
            self._bind_settings_wheel_tree(frame, self._settings_canvases[name])

    def _bind_settings_wheel_tree(self, widget, canvas):
        def scroll(event):
            step = -3 if event.delta > 0 else 3
            canvas.yview_scroll(step, 'units')
            return 'break'
        widget.bind('<MouseWheel>', scroll, add='+')
        for child in widget.winfo_children():
            self._bind_settings_wheel_tree(child, canvas)

    def refresh_outlook_integration(self):
        try:
            import outlook_integration
            self.outlook_integration_state.set(outlook_integration.status())
        except Exception as exc:
            self.outlook_integration_state.set('無法讀取狀態：' + str(exc))

    def show_outlook_diagnostic(self):
        try:
            import outlook_integration
            data = outlook_integration.read_diagnostic(2600)
            messagebox.showinfo('Outlook 載入診斷', data[-4500:], parent=self.root)
        except Exception as exc:
            messagebox.showerror('Outlook 載入診斷', str(exc), parent=self.root)

    def enable_outlook_integration(self, confirm=True):
        if confirm and not messagebox.askyesno('啟用／修復 Outlook 整合',
                '請先完全關閉 Outlook。\n'
                '將重新編譯並註冊 PDFQuickSign 增益集，驗證 32／64 位元 COM 啟動。\n'
                '不修改巨集權限，也不自動寄信。要繼續嗎？', parent=self.root):
            return
        try:
            import outlook_integration
            result = outlook_integration.enable()
        except Exception as exc:
            logging.exception('Cannot enable Outlook COM add-in')
            messagebox.showerror('Outlook 整合失敗', str(exc), parent=self.root)
        else:
            messagebox.showinfo('Outlook 整合', result, parent=self.root)
        self.refresh_outlook_integration()

    def disable_outlook_integration(self):
        if not messagebox.askyesno('移除 Outlook 整合',
                '將移除目前使用者的 PDFQuickSign Outlook 按鈕註冊。\n'
                '不會修改既有郵件、簽名檔或其他增益集。確認移除？', parent=self.root):
            return
        try:
            import outlook_integration
            result = outlook_integration.disable()
        except Exception as exc:
            logging.exception('Cannot remove Outlook COM add-in')
            messagebox.showerror('Outlook 移除失敗', str(exc), parent=self.root)
        else:
            messagebox.showinfo('Outlook 整合', result, parent=self.root)
        self.refresh_outlook_integration()

    def offer_outlook_integration_once(self):
        # Ask once on first regular startup. A missing Outlook is never a popup.
        if self._outlook_prompted or os.name != 'nt':
            return
        try:
            import outlook_integration
            if not outlook_integration.outlook_available():
                return
            if outlook_integration.status() != '尚未安裝':
                self._outlook_prompted = True
                self.save_settings()
                return
        except Exception:
            logging.exception('Outlook detection failed')
            return
        self._outlook_prompted = True
        self.save_settings()
        if messagebox.askyesno('PDFQuickSign · Outlook 整合',
                '是否在傳統 Outlook 加入「簽署 PDF」按鈕？\n'
                '只需同意一次，以後可到「設定 → Outlook」移除。', parent=self.root):
            self.enable_outlook_integration(confirm=False)

    def _configure_theme(self):
        p = THEME_PALETTES.get(self.theme_choice.get(), THEME_PALETTES['清爽藍'])
        style = ttk.Style(self.root)
        if 'clam' in style.theme_names():
            style.theme_use('clam')
        light, subtle, edge = p['text'], p['subtle'], p['edge']
        base, raised, input_bg = p['panel'], p['toolbar'], p['input']
        toolbar_metrics=self._toolbar_metrics()
        # The approved artwork uses navy outlines. Keep ordinary icon/category
        # controls on a pale surface so those outlines do not disappear into a
        # dark theme button. Primary actions retain their strong filled color.
        surface_mode = self.icon_surface_choice.get()
        dark_theme = self.theme_choice.get() == '經典藍灰'
        if surface_mode == '主題深色':
            icon_surface, icon_hover = p['button'], p['hover']
            icon_foreground = '#FFFFFF'
        elif surface_mode == '淺色高對比':
            icon_surface, icon_hover = '#FFFFFF', '#E2EEFA'
            icon_foreground = '#102D49'
        else:
            icon_surface = '#DCE8F5' if dark_theme else p['panel']
            icon_hover = '#C6DBF2' if dark_theme else p['badge_bg']
            icon_foreground = '#173754'
        styles = {
            'Icon': (icon_surface, p['button_edge'], icon_hover, icon_foreground),
            'Primary': ('#286AE5', '#76AAFC', '#4387EF', '#FFFFFF'),
            'Secondary': (p['button'], p['button_edge'], p['hover'], '#FFFFFF'),
            'Sign': ('#168362', '#6AC6A4', '#219C76', '#FFFFFF'),
            'Save': ('#306CAB', '#86B3E8', '#427FBE', '#FFFFFF'),
            'Reply': ('#247A68', '#65BCAA', '#319781', '#FFFFFF'),
            'Danger': ('#AC475C', '#D98499', '#C65A72', '#FFFFFF'),
        }
        style.configure('.', background=base, foreground=light,
                        font=('Microsoft JhengHei UI', 9))
        style.configure('TFrame', background=base)
        style.configure('TLabel', background=base, foreground=light)
        style.configure('PDFQuickSign.Dim.TLabel', background=p['toolbar'], foreground=subtle)
        style.configure('PDFQuickSign.Status.TLabel', background=p['shell'], foreground=light)
        style.configure('PDFQuickSign.StatusDim.TLabel', background=p['shell'], foreground=subtle)
        for label, (bg, border, hover, foreground) in styles.items():
            name = f'PDFQuickSign.{label}.TButton'
            style.configure(name, background=bg, foreground=foreground,
                            borderwidth=1, bordercolor=border,
                            lightcolor=border, darkcolor=border,
                            focuscolor=border, relief='solid', padding=(5, 5),
                            font=('Microsoft JhengHei UI', 9, 'bold'))
            style.map(name,
                      background=[('disabled',p['edge']),('pressed',bg),('active',hover)],
                      foreground=[('disabled',subtle),('active',foreground)])
        for name,bg,border,hover,foreground in (
              ('PDFQuickSign.Icon.TButton',icon_surface,p['button_edge'],icon_hover,icon_foreground),
              ('PDFQuickSign.ToolbarPrimary.TButton','#286AE5','#76AAFC','#4387EF','#FFFFFF')):
            style.configure(name,background=bg,foreground=foreground,borderwidth=1,
                 bordercolor=border,lightcolor=border,darkcolor=border,focuscolor=border,
                 relief='solid',padding=(toolbar_metrics['pad'],toolbar_metrics['pad']),
                 font=('Microsoft JhengHei UI',toolbar_metrics['font'],'bold'))
            selected_bg = p['accent'] if name == 'PDFQuickSign.Icon.TButton' else bg
            style.map(name,background=[('selected',selected_bg),('pressed',bg),('active',hover)],
                           foreground=[('selected','#FFFFFF'),('active',foreground)])
        style.configure('PDFQuickSign.Category.TMenubutton', background=icon_surface,
                        foreground=icon_foreground, borderwidth=1, bordercolor=p['button_edge'],
                        relief='solid',padding=(toolbar_metrics['pad'],toolbar_metrics['pad']),
                        font=('Microsoft JhengHei UI',toolbar_metrics['font'],'bold'))
        self._icon_surface_colors = (icon_surface, icon_hover, icon_foreground)
        style.map('PDFQuickSign.Category.TMenubutton',
                  background=[('selected',p['accent']),('pressed',icon_hover),('active',icon_hover)],
                  foreground=[('selected','#FFFFFF'),('active',icon_foreground)])
        style.configure('PDFQuickSign.Dark.TEntry', fieldbackground=input_bg,
                        background=input_bg, foreground=light, insertcolor=light,
                        bordercolor=edge, lightcolor=edge, darkcolor=edge, padding=(4, 4))
        style.configure('PDFQuickSign.Toolbar.TEntry',fieldbackground=input_bg,
                        background=input_bg,foreground=light,insertcolor=light,
                        bordercolor=edge,lightcolor=edge,darkcolor=edge,
                        padding=(6,toolbar_metrics['pad']+3),
                        font=('Microsoft JhengHei UI',toolbar_metrics['font']))
        style.configure('PDFQuickSign.Path.TEntry', fieldbackground=input_bg,
                        background=input_bg, foreground=light, bordercolor=edge,
                        lightcolor=edge, darkcolor=edge, padding=(7, 5))
        style.map('PDFQuickSign.Path.TEntry', foreground=[('readonly', light)],
                  fieldbackground=[('readonly',input_bg)])
        style.configure('PDFQuickSign.Dark.TSpinbox', fieldbackground=input_bg,
                        background=raised, foreground=light, arrowcolor=light,
                        bordercolor=edge, lightcolor=edge, darkcolor=edge, padding=(3, 3))
        style.configure('PDFQuickSign.Dark.TCheckbutton', background=base,
                        foreground=light, indicatorcolor=input_bg, padding=(2, 2))
        style.map('PDFQuickSign.Dark.TCheckbutton',
                  background=[('active',base)],
                  indicatorcolor=[('selected',p['accent'])],
                  foreground=[('active',light)])
        for name in ('PDFQuickSign.Dark.TCombobox', 'PDFQuickSign.Theme.TCombobox'):
            style.configure(name, fieldbackground=input_bg, background=base,
                            foreground=light, arrowcolor=p['accent'],
                            bordercolor=edge, padding=(4, 4))
            style.map(name, fieldbackground=[('readonly', input_bg)],
                      foreground=[('readonly',light)],
                      selectbackground=[('readonly',input_bg)],
                      selectforeground=[('readonly',light)])
        style.configure('PDFQuickSign.Toolbar.TCombobox',fieldbackground=input_bg,
                        background=base,foreground=light,arrowcolor=p['accent'],
                        bordercolor=edge,padding=(6,toolbar_metrics['pad']+3),
                        font=('Microsoft JhengHei UI',toolbar_metrics['font']))
        style.map('PDFQuickSign.Toolbar.TCombobox',fieldbackground=[('readonly',input_bg)],
                  foreground=[('readonly',light)],selectbackground=[('readonly',input_bg)],
                  selectforeground=[('readonly',light)])
        self.root.option_add('*TCombobox*Listbox.background', input_bg)
        self.root.option_add('*TCombobox*Listbox.foreground', light)
        style.configure('PDFQuickSign.TNotebook', background=p['shell'], borderwidth=0,
                        tabmargins=(0, 0, 0, 0))
        style.configure('PDFQuickSign.TNotebook.Tab', background=p['tab'], foreground='#FFFFFF',
                        padding=(11, 7), borderwidth=0,
                        font=('Microsoft JhengHei UI', 10, 'bold'))
        style.map('PDFQuickSign.TNotebook.Tab',
                  background=[('selected',p['selected']),('active',p['hover'])],
                  foreground=[('selected','#FFFFFF'),('active','#FFFFFF')],
                  # Some Windows ttk themes reduce selected-tab padding.  Map
                  # both states explicitly so selection changes colour only,
                  # never the tab's apparent size.
                  padding=[('selected',(11,7)),('!selected',(11,7))])
        for direction in ('Vertical', 'Horizontal'):
            style.configure(f'PDFQuickSign.Dark.{direction}.TScrollbar',
                            background=p['button_edge'], troughcolor=p['canvas'],
                            arrowcolor=light, bordercolor=p['edge'])

    def _switch_theme(self, event=None, persist=True):
        """Update existing Tk and ttk widgets in place, without rebuilding the app."""
        p = THEME_PALETTES.get(self.theme_choice.get(), THEME_PALETTES['清爽藍'])
        self._configure_theme()
        # Colors captured from the original shell, before first theme change.
        # This is deliberately limited to application chrome (never PDF pixels).
        color_roles = {
            '#1d2d43': 'shell', '#2b415f': 'toolbar', '#304965': 'panel',
            '#18283e': 'canvas', '#3b5574': 'edge', '#254a90': 'selected',
            '#225c50': 'success_bg', '#b4ffda': 'success_fg',
            '#f5f8ff': 'text', '#cedbf0': 'subtle', '#e3ecfc': 'subtle',
            '#c6d7e8': 'subtle', '#9cc7ff': 'accent', '#99b4d5': 'edge',
            '#789ac2': 'edge', '#233a55': 'toolbar', '#d7e6f5': 'text',
            '#b7d5f4': 'subtle', '#f7faff': 'input', '#172b46': 'text',
        }
        def apply(widget):
            if widget not in self._theme_original_colors:
                original = {}
                for key in ('background', 'foreground', 'activebackground', 'activeforeground'):
                    try:
                        value = widget.cget(key)
                        original[key] = value
                    except (tk.TclError, TypeError):
                        pass
                self._theme_original_colors[widget] = original
            for key, value in self._theme_original_colors[widget].items():
                role = color_roles.get(str(value).lower())
                if role is not None:
                    try: widget.configure(**{key: p[role]})
                    except (tk.TclError, TypeError): pass
            for child in widget.winfo_children():
                apply(child)
        apply(self.root)
        self._sync_toolbar_group_colors()
        for state in (list(getattr(self, '_plugin_tabs', {}).values()) +
                      list(getattr(self, '_ribbon_plugin_instances', {}).values()) +
                      list(getattr(self, '_plugin_command_runs', {}).values())):
            frame = state.get('frame')
            if frame is not None and frame.winfo_exists():
                frame.configure(background=p['panel'])
            service = state.get('service')
            if service: service.emit('theme_changed', dict(p))
        for _, menu in self._menu_refs:
            try:
                menu.configure(background=p['panel'], foreground=p['text'],
                               activebackground=p['selected'], activeforeground='#FFFFFF')
            except tk.TclError:
                pass
        self._refresh_stamp_color_preview()
        if hasattr(self, 'canvas'):
            self.render()
        if persist:
            self.setting_changed('theme')

    def _sync_toolbar_group_colors(self):
        from fluent_icons import fluent_icon
        palette = THEME_PALETTES.get(self.theme_choice.get(), THEME_PALETTES['清爽藍'])
        if hasattr(self, '_toolbar_tab_strip'):
            self._toolbar_tab_strip.configure(bg=palette['toolbar'])
            self._toolbar_command_row.configure(bg=palette['panel'])
            self._toolbar_group_anchor.configure(bg=palette['edge'])
        for name, button in getattr(self, '_toolbar_group_buttons', {}).items():
            selected = name == getattr(self, '_active_toolbar_group', None)
            spec_obj = getattr(self, '_ribbon_plugin_specs', {}).get(name)
            routed_icon = self._NATIVE_PLUGIN_ROUTING.get(spec_obj.id, (None, None, None))[1] if spec_obj else None
            icon_name = routed_icon or {'簽署':'pen', '預覽':'preview-eye',
                         '文件':'page', 'PDF 編輯':'editor',
                         '外掛':'plugin', '翻譯':'translate'}.get(name, 'plugin')
            selected_ink = '#FFFFFF'
            try:
                icon = toolbar_icon(icon_name, self._toolbar_metrics()['icon'])
            except Exception:
                icon = fluent_icon(icon_name, self._toolbar_metrics()['icon'],
                                   selected_ink if selected else palette['text'])
            if icon is not None:
                photo = ImageTk.PhotoImage(icon, master=self.root)
                self._icon_images['group-themed:' + name] = photo
                button.configure(image=photo)
            button.configure(bg=palette['accent'] if selected else palette['toolbar'],
                             fg=selected_ink if selected else palette['text'],
                             activebackground=palette['accent'] if selected else palette['panel'],
                             activeforeground=selected_ink, relief='flat')
            frame = self._toolbar_groups.get(name)
            if frame is not None:
                frame.configure(bg=palette['panel'], highlightbackground=palette['edge'])

    def _group_label(self, parent, text, dim=False):
        tk.Label(parent, text=text, bg='#304965', fg='#CEDBF0' if dim else '#F5F8FF',
                 font=('Microsoft JhengHei UI', 9)).pack(side='left', padx=(3, 0))

    def _control_gap(self, parent):
        tk.Frame(parent, bg='#99B4D5', width=1, height=22).pack(side='left', padx=9)

    def goto_page(self, event=None):
        if self._pdf_editor is not None:
            try:
                page = int(self.page_number.get())-1
            except (ValueError, TypeError):
                self._pdf_editor.render()
                return
            self._pdf_editor.goto_page_index(page)
            self.canvas.focus_set()
            return
        if self.active not in self.files:
            self.page_number.set('—')
            return
        item = self.files[self.active]
        try:
            new_page = int(self.page_number.get()) - 1
        except (ValueError, TypeError):
            self.render()
            return
        if 0 <= new_page < len(item['doc']):
            item['page'] = new_page
        self.render()
        self.canvas.focus_set()

    def _icon_button(self, parent, icon_name, command, tooltip, label=None,
                     style='PDFQuickSign.Icon.TButton'):
        image = ImageTk.PhotoImage(toolbar_icon(icon_name,self._toolbar_metrics()['icon']),master=self.root)
        self._icon_images[f'{icon_name}:{len(self._icon_images)}'] = image
        props = {'image':image, 'command':command, 'style':style, 'cursor':'hand2'}
        if label is not None:
            props.update(text=label, compound='left')
        button = ttk.Button(parent, **props)
        button.pack(side='left', padx=2)
        self._toolbar_icon_widgets.append((button,icon_name,'button'))
        self._responsive_toolbar_meta[button] = {
            'kind': 'button',
            'label': label or '',
            'collapsible': bool(label) and label != '數位簽章',
        }
        self._tooltips.append(HoverTip(button, tooltip))
        return button

    def _toolbar_divider(self, parent):
        # Separate functional groups, not individual buttons; maintain one row.
        tk.Frame(parent, width=2, bg='#789AC2', height=28).pack(side='left', padx=(9, 9), pady=3)

    def _toggle_date_adjustment(self):
        self.mode.set('date' if self.adjust_date.get() else 'signature')
        self.setting_changed()
        self.render()

    def _sync_adjustment_from_mode(self, *_):
        desired = self.mode.get() == 'date'
        if self.adjust_date.get() != desired:
            self.adjust_date.set(desired)
        self.setting_changed()


    def open_signature_explorer(self):
        """Restore R20 folder signature inventory without altering signed files.

        The table identifies whether signature data exists; it does not claim a
        trusted certificate, intact signed revision, or Adobe-valid signature.
        """
        existing = getattr(self, '_signature_explorer', None)
        if existing is not None:
            try:
                if existing.win.winfo_exists() and not existing._closed:
                    existing.win.lift()
                    existing.win.focus_set()
                    return existing
            except (AttributeError, tk.TclError):
                pass
        if self.active and self.active in self.files:
            initial = os.path.dirname(os.path.abspath(self.active))
        elif self._active_office_path:
            initial = os.path.dirname(os.path.abspath(self._active_office_path))
        else:
            saved = os.path.abspath(os.path.expanduser(self.output_dir.get().strip() or '~'))
            initial = saved if os.path.isdir(saved) else os.path.expanduser('~')
        try:
            from pdf_signature_explorer import SignatureExplorer
            explorer = SignatureExplorer(
                self.root, start_dir=initial,
                open_pdf=self.open_document, sign_file=self._sign_from_explorer,
                theme=THEME_PALETTES.get(self.theme_choice.get(), THEME_PALETTES['清爽藍']))
            self._signature_explorer = explorer
            return explorer
        except Exception as exc:
            logging.exception('Open folder signature explorer failed')
            messagebox.showerror('無法開啟資料夾簽章檢查', str(exc), parent=self.root)
            return None

    def _sign_from_explorer(self, path):
        """Require explicit selection and normal PDF/Office signing confirmations."""
        if self.open_document(path):
            return self.sign_active_document()
        return None

    def _build_document_tools_panel(self, viewer):
        """Build translation/Mermaid controls inside the main document viewport."""
        panel = tk.Frame(viewer, bg='#18283E')
        self._document_tools_panel = panel
        head = tk.Frame(panel, bg='#233A55')
        head.pack(fill='x')
        self._document_tool_title = tk.Label(head, text='文件工具', bg='#233A55', fg='#F5F8FF',
                 font=('Microsoft JhengHei UI', 13, 'bold'))
        self._document_tool_title.pack(side='left', padx=14, pady=10)
        ttk.Button(head,text='返回目前文件',command=lambda:self._show_document_tool()).pack(side='right',padx=8)
        self._workspace_status = tk.StringVar(value='請先從 PDF／Office 文件開啟工作分頁。')
        tk.Label(head, textvariable=self._workspace_status, bg='#233A55', fg='#B7D5F4',
                 font=('Microsoft JhengHei UI', 9)).pack(side='right', padx=14)
        body = tk.Frame(panel, bg='#18283E')
        body.pack(fill='both', expand=True, padx=18, pady=14)
        self._translation_tool_panel = tk.Frame(body, bg='#18283E')
        self._mermaid_tool_panel = tk.Frame(body, bg='#18283E')
        self._chat_tool_panel = tk.Frame(body, bg='#18283E')
        self._ocr_tool_panel = tk.Frame(body, bg='#18283E')

        def label(parent, text):
            tk.Label(parent, text=text, bg='#18283E', fg='#D7E6F5', anchor='w',
                     font=('Microsoft JhengHei UI', 10, 'bold')).pack(fill='x', pady=(10, 4))

        trans = self._translation_tool_panel
        tk.Label(trans, text='直接翻譯目前文件', bg='#18283E', fg='#F5F8FF',
                 font=('Microsoft JhengHei UI', 17, 'bold')).pack(anchor='w', pady=(10, 4))
        tk.Label(trans, text='原始檔不覆寫；後端 API 回傳原格式文件，PDF 或 Office 版面、圖片與頁面大小由翻譯後端保留。',
                 bg='#18283E', fg='#9CC7FF', anchor='w', justify='left', wraplength=850).pack(fill='x')
        self._translation_url = tk.StringVar()
        row = tk.Frame(trans, bg='#18283E'); row.pack(fill='x', pady=10)
        tk.Label(row, text='目標語言', bg='#18283E', fg='#D7E6F5').pack(side='left')
        self._translation_target = tk.StringVar(value='繁體中文')
        ttk.Combobox(row, textvariable=self._translation_target, state='readonly', width=13,
                     values=('繁體中文','英文','日文','法文','簡體中文')).pack(side='left', padx=(7, 18))
        tk.Label(row, text='處理策略', bg='#18283E', fg='#D7E6F5').pack(side='left')
        self._translation_mode = tk.StringVar(value='layout')
        ttk.Combobox(row, textvariable=self._translation_mode, state='readonly', width=12,
                     values=('layout','balanced','semantic')).pack(side='left', padx=7)
        ttk.Button(trans, text='直接翻譯並開啟結果分頁',
                   command=self._translate_workspace_document).pack(anchor='w', pady=7)

        mer = self._mermaid_tool_panel
        tk.Label(mer, text='Mermaid 圖表分頁', bg='#18283E', fg='#F5F8FF',
                 font=('Microsoft JhengHei UI', 17, 'bold')).pack(anchor='w', pady=(10, 4))
        tk.Label(mer, text='圖表會先預覽，再建立一頁未簽署 PDF。產生後可用「跨文件頁面」拖曳複製到任何已開啟 PDF。',
                 bg='#18283E', fg='#9CC7FF', anchor='w', justify='left', wraplength=850).pack(fill='x')
        self._mermaid_url = tk.StringVar()
        label(mer, '需求或 Mermaid 原始碼')
        self._mermaid_text = tk.Text(mer, height=8, wrap='word', bg='#F7FAFF', fg='#172B46',
                                     insertbackground='#172B46', font=('Microsoft JhengHei UI', 10))
        self._mermaid_text.pack(fill='x')
        row = tk.Frame(mer, bg='#18283E'); row.pack(fill='x', pady=8)
        self._mermaid_kind = tk.StringVar(value='request')
        ttk.Combobox(row, textvariable=self._mermaid_kind, state='readonly', width=15,
                     values=('request','code')).pack(side='left')
        ttk.Button(row, text='產生預覽', command=self._render_workspace_mermaid).pack(side='left', padx=8)
        ttk.Button(row, text='AI 產生程式碼', command=self._generate_mermaid_ai).pack(side='left', padx=4)
        ttk.Button(row, text='匯出 PNG', command=self._export_mermaid_png).pack(side='left', padx=4)
        self._mermaid_pdf_button = ttk.Button(row, text='建立 PDF 分頁',
                                              command=self._create_mermaid_pdf_tab, state='disabled')
        self._mermaid_pdf_button.pack(side='left')
        self._mermaid_preview_label = tk.Label(mer, bg='#18283E')
        self._mermaid_preview_label.pack(fill='both', expand=True, pady=7)

        chat=self._chat_tool_panel
        label(chat, 'AI Chat：文件問答或指定文字')
        self._chat_scope=tk.StringVar(value='目前文件')
        ttk.Combobox(chat,textvariable=self._chat_scope,state='readonly',values=('目前文件','指定文字'),width=16).pack(anchor='w')
        label(chat, '指定文字（選擇指定文字時使用）')
        self._chat_context=tk.Text(chat,height=5,wrap='word',bg='#F7FAFF',fg='#172B46',insertbackground='#172B46')
        self._chat_context.pack(fill='x')
        label(chat, '問題')
        self._chat_question=tk.Text(chat,height=3,wrap='word',bg='#F7FAFF',fg='#172B46',insertbackground='#172B46')
        self._chat_question.pack(fill='x')
        ttk.Button(chat,text='送出問題',command=self._ask_document_chat).pack(anchor='w',pady=6)
        self._chat_answer=tk.Text(chat,height=10,wrap='word',bg='#F7FAFF',fg='#172B46',insertbackground='#172B46')
        self._chat_answer.pack(fill='both',expand=True)
        ocr=self._ocr_tool_panel
        label(ocr,'OCR：為目前 PDF 建立可搜尋文字層')
        self._ocr_language=tk.StringVar(value='eng')
        ttk.Entry(ocr,textvariable=self._ocr_language).pack(anchor='w')
        ttk.Button(ocr,text='開始 OCR',command=self._run_integrated_ocr).pack(anchor='w',pady=8)

    def _workspace_source(self):
        source = self.active if self.active in self.files else self._active_office_path
        if source and os.path.isfile(source):
            return source
        return self._document_workspace_source if (self._document_workspace_source and
                                                    os.path.isfile(self._document_workspace_source)) else None

    def _ensure_integrated_workspace(self, source):
        source = os.path.abspath(source)
        if self._document_workspace_source == source and self._document_workspace is not None:
            return self._document_workspace
        if self._workspace_busy:
            raise RuntimeError('目前文件工具正在處理，請等待完成後再切換來源。')
        if self._document_workspace is not None:
            self._document_workspace.close()
        from document_workspace import Workspace
        self._document_workspace = Workspace(source)
        self._document_workspace_source = source
        self._translation_url.set(self._document_workspace.settings.get('translation_url',''))
        self._mermaid_url.set(self._document_workspace.settings.get('mermaid_url',''))
        self._mermaid_preview_path = None
        self._mermaid_pdf_button.configure(state='disabled')
        return self._document_workspace

    def _ensure_document_tool_tabs(self):
        if self._document_tool_tabs:
            return
        for mode, caption in (('mermaid','◇  Mermaid'),):
            tab = ttk.Frame(self.tabs)
            self.tabs.add(tab, text=caption)
            self._document_tool_tabs[str(tab)] = mode

    def _plugin_inventory_signature(self):
        if not self.plugins_enabled:
            return ()
        root = self._plugin_root()
        try:
            rows = []
            for folder in sorted(root.iterdir()):
                if folder.name.startswith('.') or not folder.is_dir() or folder.is_symlink(): continue
                manifest = folder / 'plugin.json'
                try:
                    st = manifest.stat()
                    entry = None
                    if st.st_size <= 65536:
                        try:
                            data = json.loads(manifest.read_text(encoding='utf-8-sig'))
                            name = data.get('entry') if isinstance(data, dict) else None
                            if isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9_-]+\.py', name):
                                entry_stat = (folder / name).stat()
                                entry = (entry_stat.st_size, entry_stat.st_mtime_ns)
                        except (OSError, ValueError, RecursionError): pass
                    rows.append((folder.name, st.st_size, st.st_mtime_ns, entry))
                except OSError:
                    rows.append((folder.name, None, None, None))
            return tuple(rows)
        except OSError:
            return None

    def _poll_plugin_inventory(self):
        if not self.plugins_enabled:
            return
        try:
            signature = self._plugin_inventory_signature()
            if signature != self._plugin_watch_signature:
                if signature == self._plugin_watch_candidate:
                    if not self._plugin_settings_drafts and not any(v.get() for v in self._plugin_secret_entries.values()):
                        self._refresh_plugin_settings()
                        self._plugin_watch_signature = signature
                        self._plugin_watch_candidate = None
                else:
                    self._plugin_watch_candidate = signature
            else:
                self._plugin_watch_candidate = None
        except Exception:
            logging.exception('Plugin inventory refresh failed')
        finally:
            if self.root.winfo_exists(): self.root.after(1500, self._poll_plugin_inventory)

    def _plugin_root(self):
        base = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
        # A development build inside this project uses the project plugin
        # directory, so a clean rebuild cannot delete user-installed plugins.
        if getattr(sys, 'frozen', False) and base.name == 'PDFQuickSign' and base.parent.name == 'Release_cxfreeze':
            project = base.parent.parent
            if (project / 'setup_cxfreeze.py').is_file():
                return project / 'plugins'
        return base / 'plugins'

    def _populate_plugin_menu(self, menu):
        menu.delete(0, 'end')
        if not self.plugins_enabled:
            menu.add_command(label='本次啟動未載入外掛', state='disabled')
            return
        from plugin_host import discover_plugins, missing_plugin_modules
        menu.add_command(label='安裝外掛資料夾…', command=lambda:self._install_plugin_dialog('folder'))
        menu.add_command(label='安裝外掛 ZIP…', command=lambda:self._install_plugin_dialog('zip'))
        menu.add_command(label='更新外掛資料夾…', command=lambda:self._update_plugin_dialog('folder'))
        menu.add_command(label='更新外掛 ZIP…', command=lambda:self._update_plugin_dialog('zip'))
        menu.add_command(label='還原外掛備份…', command=self._rollback_plugin_dialog)
        menu.add_command(label='開啟外掛資料夾', command=self._open_plugin_folder)
        if self._plugin_command_runs or any(state.get('service') and state['service']._jobs for state in self._plugin_tabs.values()):
            menu.add_command(label='取消所有外掛背景工作', command=self._cancel_plugin_commands)
        menu.add_separator()
        specs, errors = discover_plugins(self._plugin_root())
        specs = [s for s in specs if s.id not in getattr(self, '_removed_plugin_ids', ())]
        disabled = self._disabled_plugin_ids()
        listed = 0
        for spec in specs:
            # Integration-only plugins remain manageable from Settings > Plugins,
            # but must not appear as document tools.
            if spec.commands and all(command.surfaces == ('external',) for command in spec.commands):
                continue
            listed += 1
            missing = missing_plugin_modules(spec)
            unavailable = disabled is None or spec.id in disabled or bool(missing)
            suffix = ' · 缺少元件' if missing else (' · 已停用' if unavailable else '')
            menu.add_command(label=f'{spec.name} ({spec.version})' + suffix,
                state='disabled' if unavailable else 'normal', command=lambda item=spec:self._open_plugin(item))
        if not listed:
            menu.add_command(label='沒有可用外掛', state='disabled')
        if errors:
            menu.add_separator()
            menu.add_command(label=f'{len(errors)} 個外掛描述檔無效…',
                             command=lambda:messagebox.showwarning('外掛診斷', '\n'.join(errors), parent=self.root))

    def _populate_plugin_commands(self, menu, group, surface='menu', editor_mode=False):
        """Read declarations without importing plugins; recheck on activation."""
        menu.delete(0, 'end')
        if not self.plugins_enabled:
            menu.add_command(label='本次啟動未載入外掛', state='disabled')
            return
        from plugin_host import discover_plugins, missing_plugin_modules
        specs, _ = discover_plugins(self._plugin_root())
        disabled = self._disabled_plugin_ids()
        visible = self._plugin_toolbar_selection(specs, disabled, self._toolbar_preferences())
        has_selection = bool(editor_mode and self._pdf_editor is not None and self._pdf_editor._selected())
        count = 0
        offered_providers = set()
        for spec in specs:
            if disabled is None or spec.id in disabled: continue
            for command in spec.commands:
                overflow = 'toolbar' in command.surfaces and (spec.id, command.id) not in visible
                listed = surface in command.surfaces or (surface == 'menu' and overflow)
                if (group is not None and command.group != group) or not listed:
                    continue
                count += 1
                missing = missing_plugin_modules(spec)
                waiting = self._missing_plugin_services(command)
                suffix = ' · 缺少元件' if missing else (' · 等待服務' if waiting else '')
                menu.add_command(label=f'{command.label} ({spec.name})' + suffix,
                    state='disabled' if missing or self._plugin_command_reason(spec.id, command, allow_editor=editor_mode, has_selection=has_selection) else 'normal',
                    command=(lambda pid=spec.id, cid=command.id: self._invoke_plugin_after_editor(pid, cid)) if editor_mode else
                            (lambda pid=spec.id, cid=command.id: self._invoke_plugin_command(pid, cid)))
                if waiting and not editor_mode:
                    for _, provider in self._missing_plugin_service_pairs(command):
                        if provider in offered_providers: continue
                        offered_providers.add(provider)
                        title, available = self._service_provider_display(specs, provider, disabled)
                        caption = '開啟服務提供者：' + title
                        menu.add_command(label=caption, state='normal' if available else 'disabled',
                                         command=lambda pid=provider:self._open_service_provider(pid))
        if not count:
            menu.add_command(label='沒有已宣告的命令', state='disabled')

    @staticmethod
    def _plugin_toolbar_selection(specs, disabled, preferences=None):
        from plugin_host import missing_plugin_modules
        selected, counts = set(), {}
        if disabled is None: return selected
        preferences = preferences or {}
        for pinned in (True, False):
            for spec in specs:
                if spec.id in disabled or missing_plugin_modules(spec): continue
                for command in spec.commands:
                    if 'toolbar' not in command.surfaces: continue
                    choice = preferences.get(spec.id + ':' + command.id)
                    if pinned and choice is not True: continue
                    if not pinned and (choice is not None or command.prominence != 'common'): continue
                    if counts.get(command.group, 0) >= 2: continue
                    selected.add((spec.id, command.id))
                    counts[command.group] = counts.get(command.group, 0) + 1
        return selected

    def _toolbar_preferences(self):
        from plugin_host import plugin_toolbar_preferences
        try:
            return plugin_toolbar_preferences()
        except (OSError, ValueError):
            logging.warning('Plugin toolbar preferences could not be read')
            return None

    def _set_plugin_toolbar_preference(self, plugin_id, command_id, visible):
        from plugin_host import discover_plugins, missing_plugin_modules, set_plugin_toolbar_preference
        try:
            prefs = self._toolbar_preferences()
            if prefs is None: raise ValueError('工具列設定無法讀取，請先檢查設定檔。')
            specs, _ = discover_plugins(self._plugin_root())
            spec = next((item for item in specs if item.id == plugin_id), None)
            command = next((item for item in spec.commands if item.id == command_id and 'toolbar' in item.surfaces), None) if spec else None
            disabled = self._disabled_plugin_ids()
            if not command or disabled is None or plugin_id in disabled or missing_plugin_modules(spec):
                raise ValueError('外掛命令目前不可用，請重新整理。')
            group_keys = [item.id + ':' + cmd.id for item in specs
                          if item.id not in disabled and not missing_plugin_modules(item)
                          for cmd in item.commands if cmd.group == command.group and 'toolbar' in cmd.surfaces]
            set_plugin_toolbar_preference(plugin_id, command_id, visible, group_keys)
        except (OSError, ValueError, TimeoutError) as exc:
            messagebox.showwarning('外掛工具列', str(exc), parent=self.root)
        finally:
            self._refresh_plugin_toolbar()
            try:
                specs, _ = discover_plugins(self._plugin_root())
                selected = self._plugin_toolbar_selection(specs, self._disabled_plugin_ids(), self._toolbar_preferences())
                for key, var in self._plugin_toolbar_vars.items(): var.set(key in selected)
            except OSError:
                logging.exception('Could not refresh plugin toolbar selections')

    def _refresh_plugin_toolbar(self):
        old = set(self._declared_toolbar_buttons)
        for tip in list(self._tooltips):
            if getattr(tip, 'widget', None) in old:
                tip.hide()
                self._tooltips.remove(tip)
        self._toolbar_icon_widgets[:] = [item for item in self._toolbar_icon_widgets if item[0] not in old]
        for button in old:
            self._responsive_toolbar_meta.pop(button, None)
            image_name = str(button.cget('image'))
            for key, image in list(self._icon_images.items()):
                if str(image) == image_name: self._icon_images.pop(key, None)
            button.destroy()
        self._declared_toolbar_buttons.clear()
        self._declared_toolbar_commands.clear()
        if not self.plugins_enabled:
            return
        from plugin_host import discover_plugins
        try:
            specs, _ = discover_plugins(self._plugin_root())
        except OSError:
            logging.exception('Could not read plugin toolbar declarations')
            return
        disabled = self._disabled_plugin_ids()
        if disabled is None: return
        visible = self._plugin_toolbar_selection(specs, disabled, self._toolbar_preferences())
        # Translation and other document extensions share the generic plug-in
        # surface; the signing host no longer exposes a built-in translation UI.
        groups = {'document':'文件', 'sign':'簽署', 'translation':'文件', 'preview':'預覽'}
        for spec in specs:
            if spec.id in disabled: continue
            for command in spec.commands:
                if (spec.id, command.id) not in visible: continue
                button = self._icon_button(self._toolbar_groups[groups[command.group]], command.icon,
                    lambda pid=spec.id, cid=command.id:self._invoke_plugin_command(pid, cid),
                    f'{command.label}（{spec.name}）', label=command.label[:24])
                button.pack_configure(before=self._plugin_group_more_buttons[groups[command.group]])
                self._declared_toolbar_buttons.append(button)
                self._declared_toolbar_commands[button] = (spec, command)
        self._sync_plugin_ribbon_tab(specs, disabled)
        self._sync_ai_settings_visibility(specs, disabled)
        self._update_plugin_toolbar_availability()
        self.root.after_idle(self._update_toolbar_overflow)

    def _sync_ai_settings_visibility(self, specs, disabled):
        """Show 'AI API' settings tab only if an enabled plugin actually uses AI."""
        if not hasattr(self, '_settings_groups') or not hasattr(self, 'settings_group'):
            return
        uses_ai = False
        if disabled is not None:
            for spec in specs:
                if spec.id in disabled:
                    continue
                if any(getattr(f, 'category', '') == 'ai' for f in getattr(spec, 'settings', ())):
                    uses_ai = True
                    break
                if any('ai' in str(getattr(c, 'group', '')).lower() or 'ai' in str(getattr(c, 'id', '')).lower()
                       for c in getattr(spec, 'commands', ())):
                    uses_ai = True
                    break
        optional = []
        if uses_ai:
            optional.append('AI API')
        if has_feature('outlook'):
            optional.append('Outlook')
        if optional:
            self._settings_groups['連線與整合'] = tuple(optional)
        else:
            self._settings_groups.pop('連線與整合', None)
        self.settings_group.configure(values=tuple(self._settings_groups))
        if not uses_ai:
            ai_host = self._settings_tab_hosts.get('AI API')
            if ai_host is not None and str(ai_host) in self.settings_tabs.tabs():
                self.settings_tabs.hide(ai_host)
            if self.settings_group.get() not in self._settings_groups:
                self._select_settings_group('簽署設定')

    _NATIVE_PLUGIN_ROUTING = {
        'signature-audit': ('簽章狀態盤點', 'folder-audit', 'tab'),
        'signature-management': ('簽署', 'sig-manage', 'button'),
        'outlook-integration': ('簽署', 'mail', 'button'),
        'document-compare': ('預覽', 'compare', 'button'),
        'office-viewer': ('預覽', 'office-doc', 'button'),
        'ocr': ('文件', 'search', 'button'),
        'translation': ('文件', 'translate', 'button'),
        'translation-provider': ('文件', 'translate', 'button'),
        'batch-tools': ('文件', 'batch-ocr', 'button'),
        'ai-chat': ('文件', 'chat', 'button'),
    }

    def _sync_plugin_ribbon_tab(self, specs, disabled):
        """Integrate installed plugins seamlessly into native ribbon tabs & toolbars."""
        if not hasattr(self, '_toolbar_tab_strip') or not hasattr(self, '_toolbar_command_row'):
            return
        from plugin_host import missing_plugin_modules
        active_specs = []
        if disabled is not None:
            for spec in specs:
                if spec.id in disabled or missing_plugin_modules(spec):
                    continue
                if spec.commands and all(c.surfaces == ('external',) for c in spec.commands):
                    continue
                active_specs.append(spec)
        # Clear previously injected native plugin buttons inside built-in groups
        for btn in list(getattr(self, '_native_plugin_group_buttons', [])):
            self._responsive_toolbar_meta.pop(btn, None)
            self._toolbar_icon_widgets[:] = [x for x in self._toolbar_icon_widgets if x[0] is not btn]
            if btn.winfo_exists():
                btn.destroy()
        self._native_plugin_group_buttons = []

        desired_tabs = {}
        for spec in active_specs:
            route = self._NATIVE_PLUGIN_ROUTING.get(spec.id)
            if route and route[2] == 'button' and route[0] in self._toolbar_groups:
                target_group, icon_key, _ = route
                self._ribbon_plugin_specs[spec.name] = spec
                more_btn = self._plugin_group_more_buttons.get(target_group)
                btn = self._icon_button(
                    self._toolbar_groups[target_group], icon_key,
                    lambda tab_name=spec.name: self._activate_ribbon_plugin(tab_name, keep_group=target_group),
                    f'{spec.name}：在同一個工作區直接開啟', label=spec.name[:10])
                if more_btn is not None and more_btn.winfo_exists():
                    btn.pack_configure(before=more_btn)
                self._native_plugin_group_buttons.append(btn)
            else:
                desired_tabs[spec.name] = spec

        # Remove standalone ribbon tabs for plugins no longer active or moved to buttons
        for old_name in list(self._toolbar_group_buttons):
            if old_name in ('簽署', '預覽', '文件', 'PDF 編輯'):
                continue
            if old_name not in desired_tabs:
                old_spec = self._ribbon_plugin_specs.pop(old_name, None)
                if old_spec is not None:
                    inst_state = self._ribbon_plugin_instances.pop(old_spec.id, None)
                    if inst_state is not None:
                        try:
                            close_fn = getattr(inst_state['instance'], 'close', None)
                            if callable(close_fn):
                                close_fn()
                        except Exception:
                            pass
                        inst_state['service'].close()
                        if inst_state['frame'].winfo_exists():
                            inst_state['frame'].destroy()
                btn = self._toolbar_group_buttons.pop(old_name)
                self._toolbar_icon_widgets[:] = [x for x in self._toolbar_icon_widgets if x[0] is not btn]
                if btn.winfo_exists():
                    btn.destroy()
                if old_name in self._toolbar_groups:
                    frame = self._toolbar_groups.pop(old_name)
                    if frame.winfo_exists():
                        frame.destroy()
                if self._active_toolbar_group == old_name:
                    self._toggle_toolbar_group('簽署')

        # Add standalone native ribbon tabs (e.g. 簽章狀態盤點 or custom workspace plugins)
        for name, spec in desired_tabs.items():
            self._ribbon_plugin_specs[name] = spec
            if name not in self._toolbar_group_buttons:
                route = self._NATIVE_PLUGIN_ROUTING.get(spec.id)
                icon_key = route[1] if route else 'plugin'
                image = ImageTk.PhotoImage(toolbar_icon(icon_key, self._toolbar_metrics()['icon']), master=self.root)
                self._icon_images[f'group:{name}'] = image
                button = tk.Button(
                    self._toolbar_tab_strip, text=name, image=image, compound='left',
                    bg='#D6E6FA', fg='#172B46', activebackground='#F7FAFF',
                    activeforeground='#172B46', relief='flat', bd=0,
                    highlightthickness=0, padx=12, pady=2, cursor='hand2',
                    font=('Microsoft JhengHei UI', 10),
                    command=lambda tab_name=name: self._activate_toolbar_tab(tab_name))
                button.pack(side='left', padx=1)
                self._toolbar_icon_widgets.append((button, icon_key, 'group'))
                self._tooltips.append(HoverTip(button, f'{name}（v{spec.version}）：點選切換至整合工作區'))
                self._toolbar_group_buttons[name] = button
                plugin_bar = tk.Frame(
                    self._toolbar_command_row, bg='#F7FAFF', bd=0, highlightthickness=1,
                    highlightbackground='#B0C9E9')
                self._toolbar_groups[name] = plugin_bar
                self._toolbar_divider(plugin_bar)
                self._icon_button(
                    plugin_bar, icon_key, lambda tab_name=name: self._activate_ribbon_plugin(tab_name),
                    f'開啟 {name} 工作區', label=f'開啟{name[:10]}')
        self._sync_toolbar_group_colors()

    def _missing_plugin_service_pairs(self, command):
        registry = getattr(self, '_plugin_service_registry', {})
        missing = []
        for name, provider in command.required_services:
            entry = registry.get(name)
            owner = entry.get('owner') if isinstance(entry, dict) else None
            if owner is None or owner.closed or owner.plugin_id != provider:
                missing.append((name, provider))
        return missing

    @staticmethod
    def _service_provider_display(specs, plugin_id, disabled):
        from plugin_host import missing_plugin_modules
        spec = next((item for item in specs if item.id == plugin_id), None)
        if not spec: return plugin_id + '（未安裝）', False
        if disabled is None: return spec.name + '（狀態無法讀取）', False
        if plugin_id in disabled: return spec.name + '（已停用）', False
        if missing_plugin_modules(spec): return spec.name + '（缺少相依元件）', False
        return spec.name, True

    def _missing_plugin_services(self, command):
        return [name + '（' + provider + '）' for name, provider in self._missing_plugin_service_pairs(command)]

    def _open_service_provider(self, plugin_id):
        from plugin_host import discover_plugins, missing_plugin_modules
        specs, _ = discover_plugins(self._plugin_root())
        spec = next((item for item in specs if item.id == plugin_id), None)
        disabled = self._disabled_plugin_ids()
        if not spec or disabled is None or plugin_id in disabled or missing_plugin_modules(spec):
            messagebox.showwarning('外掛服務', '提供者未安裝、已停用或缺少相依元件；請檢查「設定 → 外掛」。', parent=self.root)
            return
        already_open = any(state['id'] == plugin_id for state in self._plugin_tabs.values())
        self._open_plugin(spec)
        if already_open:
            messagebox.showinfo('外掛服務', '提供者已開啟但服務尚未就緒，請在該外掛中完成啟動或檢查設定。', parent=self.root)

    def _plugin_command_reason(self, plugin_id, command, allow_editor=False, has_selection=False):
        from plugin_services import plugin_workers_active
        if self._pdf_editor is not None and not allow_editor:
            return '請先套用編輯或關閉 PDF 編輯工具列。'
        if command.requires_selection and not has_selection:
            return '請在 PDF 編輯器中先選取物件，再從右鍵執行。'
        missing = self._missing_plugin_services(command)
        if missing:
            return '請先開啟提供服務的外掛：' + '、'.join(missing)
        if plugin_id in self._plugin_command_runs:
            return '此外掛的背景工作尚未完成。'
        if any(state['id'] == plugin_id for state in self._plugin_tabs.values()):
            if command.mode != 'workspace':
                return '此外掛的工作頁已開啟，請先關閉工作頁。'
            if any(state['id'] == plugin_id and state['service']._jobs
                   for state in self._plugin_tabs.values()):
                return '此外掛的背景工作尚未完成。'
        if plugin_workers_active(plugin_id):
            return '此外掛先前的背景工作尚未結束，請稍候。'
        if command.requires == 'none': return ''
        selected = self.tabs.select() if hasattr(self, 'tabs') else ''
        pdf = any(str(item['tab']) == selected for item in self.files.values())
        office = any(str(item['tab']) == selected for item in self.office_files.values())
        if command.requires == 'pdf' and not pdf: return '請先選取 PDF 文件分頁。'
        if command.requires == 'office' and not office: return '請先選取 Office 文件分頁。'
        if command.requires == 'document' and not (pdf or office): return '請先選取文件分頁。'
        return ''

    def _invoke_plugin_after_editor(self, plugin_id, command_id):
        editor = self._pdf_editor
        if editor is None:
            self._invoke_plugin_command(plugin_id, command_id)
            return
        if editor.session.dirty or editor._inline is not None:
            if not messagebox.askyesno('套用編輯並執行外掛',
                    '目前有未套用的編輯。要先套用成未簽署工作稿，再執行外掛嗎？', parent=self.root):
                return
        if editor._inline is not None:
            editor._apply_inline()
            if editor._inline is not None: return
        try:
            selection = editor.plugin_selection()
        except ValueError as exc:
            messagebox.showwarning('外掛選取內容', str(exc), parent=self.root)
            return
        if editor.session.dirty:
            if not editor.save_for_signing(): return
        else:
            editor._close_editor()
        if self._pdf_editor is None:
            context = None
            if selection['items']:
                from plugin_services import PluginServices
                service = PluginServices(self, '__host_selection')
                try:
                    snapshot = service.read_pdf_snapshot()
                    if snapshot['page'] != selection['page']:
                        raise RuntimeError('目前頁面已變更，請重新選取。')
                    context = {'document_token':snapshot['document']['token'],
                               'revision':snapshot['revision'], 'selection':selection}
                except Exception as exc:
                    messagebox.showwarning('外掛選取內容', '無法確認選取內容所屬的工作稿：' + str(exc), parent=self.root)
                    return
                finally:
                    service.close()
            self._invoke_plugin_command(plugin_id, command_id, invocation_context=context)

    def _update_plugin_toolbar_availability(self):
        from plugin_host import missing_plugin_modules
        for button, (spec, command) in self._declared_toolbar_commands.items():
            if button.winfo_exists():
                button.configure(state='disabled' if missing_plugin_modules(spec) or self._plugin_command_reason(spec.id, command) else 'normal')
        self._update_plugin_job_controls()

    def _update_plugin_job_controls(self):
        from plugin_services import plugin_workers_active
        states = list(self._plugin_tabs.values()) + list(self._plugin_command_runs.values())
        for plugin_id, (label, button) in getattr(self, '_plugin_job_controls', {}).items():
            services = [state['service'] for state in states if state['id'] == plugin_id and state.get('service')]
            jobs = [job for service in services for job in service._jobs.values()]
            calls = sum(int(service.has_service_calls()) for service in services)
            waiting = plugin_workers_active(plugin_id)
            if jobs or calls:
                cancelled = sum(1 for job in jobs if job[0].is_set())
                text = f'背景工作：{len(jobs)} 項' + (f'（{cancelled} 項取消中）' if cancelled else '')
                if len(jobs) == 1 and not cancelled:
                    progress = next((service._job_progress.get(job_id)
                                     for service in services for job_id in service._jobs
                                     if service._job_progress.get(job_id)), None)
                    if progress: text += '（' + progress + '）'
                if calls: text += '／服務使用中'
            elif waiting:
                text = '背景工作：取消中，等待結束'
            else:
                text = '背景工作：無'
            label.set(text)
            if button.winfo_exists():
                button.configure(state='normal' if jobs or calls else 'disabled')

    def _cancel_plugin_jobs(self, plugin_id):
        states = list(self._plugin_tabs.values()) + list(self._plugin_command_runs.values())
        for state in states:
            if state['id'] != plugin_id: continue
            service = state['service']
            for job_id in list(service._jobs): service.cancel_job(job_id)
            service.cancel_service_calls()
        self._update_plugin_job_controls()
        self.status.config(text='已要求取消該外掛的背景工作；等待目前作業結束。')

    def _invoke_plugin_command(self, plugin_id, command_id, invocation_context=None):
        from plugin_host import discover_plugins, missing_plugin_modules
        specs, _ = discover_plugins(self._plugin_root())
        spec = next((item for item in specs if item.id == plugin_id), None)
        command = next((entry for entry in spec.commands if entry.id == command_id), None) if spec else None
        if not command:
            messagebox.showwarning('外掛命令', '外掛或命令已變更，請重新開啟選單。', parent=self.root)
            return
        missing = missing_plugin_modules(spec)
        if missing:
            messagebox.showwarning('外掛命令', '缺少相依元件：' + '、'.join(missing), parent=self.root)
            return
        disabled = self._disabled_plugin_ids()
        if disabled is None or plugin_id in disabled:
            messagebox.showwarning('外掛命令', '外掛已停用或啟用狀態無法讀取。', parent=self.root)
            return
        self._sync_plugin_source_selection()
        has_selection = bool(isinstance(invocation_context, dict) and
                             isinstance(invocation_context.get('selection'), dict) and
                             invocation_context['selection'].get('items'))
        reason = self._plugin_command_reason(plugin_id, command, has_selection=has_selection)
        if reason:
            messagebox.showwarning('外掛命令', reason, parent=self.root)
            return
        if invocation_context is not None:
            from plugin_services import PluginServices
            verifier = PluginServices(self, '__host_selection', invocation_context=invocation_context)
            try:
                verifier.get_invocation_context()
            except Exception:
                messagebox.showwarning('外掛選取內容', '文件或選取範圍已變更，請重新選取後再執行。', parent=self.root)
                return
            finally:
                verifier.close()
        if command.mode == 'workspace':
            existing = next((tab for tab, state in self._plugin_tabs.items() if state['id'] == plugin_id), None)
            if existing:
                service = self._plugin_tabs[existing]['service']
                service._set_invocation_context(invocation_context)
                try:
                    context = service.get_invocation_context()
                except Exception:
                    service._set_invocation_context(None)
                    messagebox.showwarning('外掛選取內容', '文件或選取範圍已變更，請重新選取後再執行。', parent=self.root)
                    return
                self.tabs.select(existing)
                service.emit('invocation_context_changed', context)
                # Opt in: older workspace plugins expect repeated commands only
                # to focus their existing tab, so never call run_command twice.
                handler = getattr(self._plugin_tabs[existing]['instance'], 'on_workspace_command', None)
                if callable(handler):
                    try:
                        handler(command_id)
                    except Exception as exc:
                        logging.exception('Failed to dispatch workspace command %s for %s', command_id, plugin_id)
                        messagebox.showerror('外掛命令執行失敗', str(exc), parent=self.root)
                return
        self._open_plugin(spec, command_id=command_id, invocation_context=invocation_context)

    def _sync_plugin_source_selection(self):
        """Resolve queued notebook selection changes before consulting a plugin."""
        if self._pdf_editor is not None:
            return
        selected = self.tabs.select()
        selected_pdf = next((path for path, item in self.files.items() if str(item['tab']) == selected), None)
        selected_office = next((path for path, item in self.office_files.items() if str(item['tab']) == selected), None)
        if ((selected_pdf and self.active != selected_pdf) or
                (selected_office and self._active_office_path != selected_office)):
            self.on_tab()

    def _open_plugin_folder(self):
        root = self._plugin_root()
        root.mkdir(parents=True, exist_ok=True)
        if os.name == 'nt':
            os.startfile(str(root))
        else:
            messagebox.showinfo('外掛資料夾', str(root), parent=self.root)

    def _install_plugin_dialog(self, kind):
        from plugin_host import install_plugin
        source = (filedialog.askdirectory(parent=self.root, title='選擇包含 plugin.json 的外掛資料夾')
                  if kind == 'folder' else
                  filedialog.askopenfilename(parent=self.root, title='選擇外掛 ZIP',
                      filetypes=[('外掛 ZIP', '*.zip')]))
        if not source: return
        try:
            def confirm(info):
                missing = '、'.join(info['missing_modules']) or '目前未偵測到'
                diagnostics = '\n'.join(info['diagnostics']) or '入口靜態檢查未發現提示'
                runtime = info['runtime']
                runtime_text = {'host':'使用主程式共用環境', 'bundled':'外掛自帶 Python/DLL runtime',
                                'worker':'外掛自帶獨立 Worker'}[runtime['mode']]
                runtime_text += ('（無私人 runtime）' if runtime['mode'] == 'host' else
                                 f"（{runtime['files']} 個檔案，{runtime['bytes'] / 1048576:.1f} MB，雜湊已驗證）")
                return messagebox.askyesno('確認安裝外掛',
                    f"名稱：{info['name']}\n識別碼：{info['id']}\n版本：{info['version']}\n"
                    f"執行環境：{runtime_text}\n缺少的主程式共用模組：{missing}\n{diagnostics}\n\n"
                    '外掛與主程式同權限執行，請確認來源可信。模組檢查不保證版本或功能正常。\n\n安裝此外掛？', parent=self.root)
            destination = install_plugin(source, self._plugin_root(), confirm=confirm)
            if destination is None: return
            self._removed_plugin_ids.clear()
            self._refresh_plugin_settings()
            self.status.config(text='外掛已安裝：' + destination.name)
            messagebox.showinfo('外掛已安裝', '可從「文件 → 本機外掛」開啟。\n安裝位置：\n' + str(destination), parent=self.root)
        except Exception as exc:
            logging.exception('Plugin installation failed')
            messagebox.showerror('外掛安裝失敗', str(exc), parent=self.root)

    def _update_plugin_dialog(self, kind):
        from plugin_host import update_plugin
        if self._plugin_settings_drafts or any(var.get() for var in self._plugin_secret_entries.values()):
            messagebox.showwarning('更新外掛', '請先儲存或放棄外掛設定及機密輸入，再更新外掛。', parent=self.root)
            return
        source = (filedialog.askdirectory(parent=self.root, title='選擇新版外掛資料夾')
                  if kind == 'folder' else filedialog.askopenfilename(parent=self.root,
                      title='選擇新版外掛 ZIP', filetypes=[('外掛 ZIP', '*.zip')]))
        if not source: return
        try:
            def confirm(info):
                missing = '、'.join(info['missing_modules']) or '目前未偵測到'
                diagnostics = '\n'.join(info['diagnostics']) or '入口靜態檢查未發現提示'
                runtime = info['runtime']
                runtime_text = {'host':'使用主程式共用環境', 'bundled':'外掛自帶 Python/DLL runtime',
                                'worker':'外掛自帶獨立 Worker'}[runtime['mode']]
                runtime_text += ('（無私人 runtime）' if runtime['mode'] == 'host' else
                                 f"（{runtime['files']} 個檔案，{runtime['bytes'] / 1048576:.1f} MB，雜湊已驗證）")
                return messagebox.askyesno('確認更新外掛',
                    f"名稱：{info['name']}\n識別碼：{info['id']}\n"
                    f"版本：{info['old_version']} → {info['new_version']}\n"
                    f"執行環境：{runtime_text}\n缺少的主程式共用模組：{missing}\n{diagnostics}\n\n"
                    '只更新可信來源，並請先關閉其他 PDFQuickSign 程序（包含舊版）。\n'
                    '舊版會保留為備份，程式資料夾中的資料不會自動搬移。\n'
                    '模組檢查不保證版本或功能正常。\n\n繼續更新？', parent=self.root)
            result = update_plugin(source, self._plugin_root(), confirm=confirm)
            if result is None: return
            self._refresh_plugin_settings()
            messagebox.showinfo('外掛已更新',
                f"{result['id']}：{result['old_version']} → {result['new_version']}\n"
                f"舊版備份：\n{result['backup'].parent}\n\n請重新啟動主程式。", parent=self.root)
        except Exception as exc:
            logging.exception('Plugin update failed')
            messagebox.showerror('外掛更新失敗', str(exc) + '\n若外掛曾在此程序中開啟，請重新啟動後再試。', parent=self.root)

    def _remove_plugin_dialog(self, plugin_id):
        from plugin_host import remove_plugin, schedule_plugin_removal
        from plugin_lifecycle import PluginLockBusy
        from plugin_services import plugin_workers_active
        if plugin_id in self._plugin_settings_drafts or any(
                pid == plugin_id and var.get() for (pid, _), var in self._plugin_secret_entries.items()):
            messagebox.showwarning('移除外掛', '請先儲存或放棄此外掛的設定及機密輸入。', parent=self.root)
            return
        if plugin_id == 'office-viewer':
            self._close_office_viewer_plugin()
        # Close any open ribbon workspace instance for this plugin before removal
        rib_state = self._ribbon_plugin_instances.pop(plugin_id, None)
        if rib_state is not None:
            if self._active_ribbon_plugin_id == plugin_id:
                self._active_ribbon_plugin_id = None
            try:
                close_fn = getattr(rib_state['instance'], 'close', None)
                if callable(close_fn):
                    close_fn()
            except Exception:
                pass
            try:
                rib_state['service'].close()
            except Exception:
                pass
            if rib_state['frame'].winfo_exists():
                rib_state['frame'].destroy()
        def _purge_from_ui():
            self._removed_plugin_ids.add(plugin_id)
            self._plugin_expanded_ids.discard(plugin_id)
            self._plugin_settings_baselines.pop(plugin_id, None)
            self._refresh_plugin_settings()
            self._sync_context_toolbar()
            self.root.update_idletasks()
        try:
            def confirm(info):
                return messagebox.askyesno('移除外掛',
                    f"移除 {info['name']}（{info['id']}，版本 {info['version']}）？\n\n"
                    '外掛資料夾會移至備份；設定與 Windows 認證管理員中的機密會保留。'
                    '\n若要恢復，可從備份的 plugin 資料夾重新安裝。', parent=self.root)
            result = remove_plugin(self._plugin_root(), plugin_id, confirm=confirm)
            if result is None: return
            _purge_from_ui()
            messagebox.showinfo('外掛已移除',
                '備份位置：\n' + str(result['backup']) + '\n設定與機密仍保留。', parent=self.root)
        except PluginLockBusy:
            if (plugin_id in self._plugin_command_runs or plugin_workers_active(plugin_id) or
                    any(state['id'] == plugin_id for state in self._plugin_tabs.values())):
                messagebox.showwarning('外掛使用中', '請先關閉此外掛工作頁，並等背景工作結束。', parent=self.root)
                return
            if not messagebox.askyesno('排程移除外掛',
                    '此外掛仍被目前或其他 PDFQuickSign 程序鎖定。是否在下次啟動時移除並保留備份？\n\n'
                    '請先關閉所有 PDFQuickSign 視窗；若描述檔或入口已變更，將不會自動移除。', parent=self.root):
                return
            try:
                schedule_plugin_removal(self._plugin_root(), plugin_id)
                _purge_from_ui()
                messagebox.showinfo('已排程移除', '已從清單與工具列移除；下次重新啟動時會自動完成檔案移除並保留備份。', parent=self.root)
            except Exception as exc:
                messagebox.showerror('無法排程移除', str(exc), parent=self.root)
        except Exception as exc:
            logging.exception('Plugin removal failed')
            messagebox.showerror('外掛移除失敗', str(exc) + '\n若外掛曾在此程序中開啟，請重新啟動後再試。', parent=self.root)

    def _rollback_plugin_dialog(self):
        from plugin_host import rollback_plugin
        if self._plugin_settings_drafts or any(var.get() for var in self._plugin_secret_entries.values()):
            messagebox.showwarning('還原外掛', '請先儲存或放棄外掛設定及機密輸入，再還原外掛。', parent=self.root)
            return
        root = self._plugin_root()
        backup_root = root / '.plugin-backups'
        if not backup_root.is_dir():
            messagebox.showinfo('還原外掛備份', '尚無外掛更新備份。', parent=self.root)
            return
        folder = filedialog.askdirectory(parent=self.root, initialdir=str(backup_root),
            title='選擇外掛備份資料夾（識別碼下方的備份）')
        if not folder: return
        selected = Path(folder)
        if not messagebox.askyesno('還原外掛',
                '請先關閉其他 PDFQuickSign 程序，包含舊版本。\n'
                '目前版本會保留為另一份備份。\n\n繼續還原？', parent=self.root): return
        try:
            result = rollback_plugin(root, selected.parent.name, selected)
            self._refresh_plugin_settings()
            messagebox.showinfo('外掛已還原',
                f"{result['id']}：{result['old_version']} → {result['new_version']}\n"
                f"替換前的版本保留於：\n{result['backup'].parent}\n\n請重新啟動主程式。", parent=self.root)
        except Exception as exc:
            logging.exception('Plugin rollback failed')
            messagebox.showerror('外掛還原失敗', str(exc) + '\n若外掛曾在此程序中開啟，請重新啟動後再試。', parent=self.root)

    def _open_plugin(self, spec, command_id=None, invocation_context=None):
        from plugin_host import missing_plugin_modules
        from plugin_services import plugin_workers_active
        self._sync_plugin_source_selection()
        disabled = self._disabled_plugin_ids()
        if disabled is None or spec.id in disabled:
            messagebox.showwarning('外掛', '外掛已停用或啟用狀態無法讀取。', parent=self.root)
            return
        missing = missing_plugin_modules(spec)
        if missing:
            messagebox.showwarning('外掛', '缺少相依元件：' + '、'.join(missing), parent=self.root)
            return
        if self._pdf_editor is not None:
            messagebox.showwarning('外掛', '請先套用編輯或關閉 PDF 編輯工具列。', parent=self.root)
            return
        if spec.id in self._plugin_command_runs:
            messagebox.showwarning('外掛', '此外掛的背景工作尚未完成。', parent=self.root)
            return
        for tab, state in self._plugin_tabs.items():
            if state['id'] == spec.id:
                if command_id is not None:
                    messagebox.showwarning('外掛命令', '此外掛的工作頁已開啟；請先關閉工作頁再執行命令。', parent=self.root)
                    return
                self.tabs.select(tab)
                return
        if plugin_workers_active(spec.id):
            messagebox.showwarning('外掛', '此外掛先前的背景工作尚未結束，請稍候。', parent=self.root)
            return
        from plugin_host import load_plugin
        from plugin_services import PluginServices
        current = self.active if self.active in self.files else self._active_office_path
        if current:
            self._plugin_last_document = os.path.abspath(current)
        service = PluginServices(self, spec.id, invocation_context=invocation_context)
        frame = tk.Frame(self._plugin_viewer, bg=THEME_PALETTES.get(self.theme_choice.get(), THEME_PALETTES['清爽藍'])['panel'])
        tab = ttk.Frame(self.tabs)
        instance = None
        try:
            instance = load_plugin(spec, service, frame)
            command = next((item for item in spec.commands if item.id == command_id), None) if command_id else None
            if command_id is not None and command is None:
                raise ValueError('找不到外掛命令')
            if command is not None and command.mode == 'workspace':
                action = getattr(instance, 'run_command', None)
                if not callable(action): raise ValueError('功能外掛缺少命令入口')
                action(command_id)
                self.tabs.add(tab, text=spec.name)
                self._plugin_tabs[str(tab)] = {'id':spec.id, 'frame':frame, 'instance':instance, 'service':service}
                self._update_plugin_toolbar_availability()
                self.tabs.select(tab)
                return
            if command_id is not None or getattr(instance, 'command_only', False):
                state = {'id':spec.id, 'instance':instance, 'service':service, 'frame':frame, 'tab':tab}
                self._plugin_command_runs[spec.id] = state
                self._update_plugin_toolbar_availability()
                try:
                    action = getattr(instance, 'run_command' if command_id is not None else 'run', None)
                    if not callable(action): raise ValueError('功能外掛缺少命令入口')
                    if command_id is not None: action(command_id)
                    else: action()
                    service._on_idle = lambda:self._finish_plugin_command(spec.id)
                    if service._jobs:
                        self.status.config(text=f'{spec.name} 背景工作進行中；可由本機外掛選單取消。')
                    else: service._check_idle()
                except Exception:
                    self._finish_plugin_command(spec.id)
                    raise
                return
            self.tabs.add(tab, text=spec.name)
            self._plugin_tabs[str(tab)] = {'id':spec.id, 'frame':frame, 'instance':instance, 'service':service}
            self._update_plugin_toolbar_availability()
            self.tabs.select(tab)
        except Exception as exc:
            logging.exception('Failed to open plugin %s', spec.id)
            self._plugin_tabs.pop(str(tab), None)
            if str(tab) in self.tabs.tabs(): self.tabs.forget(tab)
            if instance is not None and not service.closed:
                try:
                    close = getattr(instance, 'close', None)
                    if callable(close): close()
                except Exception:
                    logging.exception('Failed to clean up plugin %s', spec.id)
            service.close()
            if frame.winfo_exists():frame.destroy()
            if tab.winfo_exists():tab.destroy()
            messagebox.showerror('外掛無法開啟', str(exc), parent=self.root)

    def _finish_plugin_command(self, plugin_id):
        state = self._plugin_command_runs.get(plugin_id)
        if not state: return
        if state['service'].has_service_calls():
            if not state.get('service_cleanup_pending'):
                state['service_cleanup_pending'] = True
                def retry():
                    state['service_cleanup_pending'] = False
                    self._finish_plugin_command(plugin_id)
                self.root.after(100, retry)
            return
        self._plugin_command_runs.pop(plugin_id, None)
        try:
            close = getattr(state['instance'], 'close', None)
            if callable(close): close()
        except Exception:
            logging.exception('Plugin command cleanup failed: %s', plugin_id)
        finally:
            state['service'].close()
            for widget in (state['frame'], state['tab']):
                if widget.winfo_exists(): widget.destroy()
            self._update_plugin_toolbar_availability()
            self._watch_plugin_workers(plugin_id)

    def _watch_plugin_workers(self, plugin_id):
        from plugin_services import plugin_workers_active
        if plugin_id in self._plugin_worker_watches or not plugin_workers_active(plugin_id): return
        self._plugin_worker_watches.add(plugin_id)
        def poll():
            if plugin_workers_active(plugin_id):
                self.root.after(250, poll)
            else:
                self._plugin_worker_watches.discard(plugin_id)
                self._update_plugin_toolbar_availability()
        self.root.after(250, poll)

    def _cancel_plugin_commands(self):
        for state in list(self._plugin_command_runs.values()) + list(self._plugin_tabs.values()):
            service = state['service']
            for job_id in list(service._jobs): service.cancel_job(job_id)
            service.cancel_service_calls()
        self._update_plugin_job_controls()
        self.status.config(text='已要求取消外掛背景工作；等待目前作業結束。')

    def _close_plugin(self, tab, check=True):
        state = self._plugin_tabs.get(str(tab))
        if not state:
            return True
        if state.get('service') and state['service'].has_service_calls():
            if check and messagebox.askyesno('外掛服務尚在使用',
                    '其他外掛仍在使用此服務。是否要求取消並等候工作結束？', parent=self.root):
                state['service'].cancel_service_calls()
                self.status.config(text='已要求取消外掛服務工作；完成後才能關閉。')
            return False
        if check and state.get('service') and state['service']._jobs:
            if not messagebox.askyesno('外掛工作尚未完成',
                    '關閉工作頁將要求取消背景工作，仍要關閉嗎？', parent=self.root):
                return False
        try:
            can_close = getattr(state['instance'], 'can_close', None)
            if check and callable(can_close) and not can_close():
                return False
            close = getattr(state['instance'], 'close', None)
            if callable(close):
                close()
        except Exception as exc:
            logging.exception('Plugin close failed: %s', state['id'])
            messagebox.showerror('外掛關閉失敗', str(exc), parent=self.root)
            return False
        if state.get('service'):state['service'].close()
        state['frame'].destroy()
        self.tabs.forget(tab)
        del self._plugin_tabs[str(tab)]
        self._update_plugin_toolbar_availability()
        self._watch_plugin_workers(state['id'])
        return True

    def _save_integration_settings(self):
        from document_workspace import Workspace
        workspace = Workspace()
        try:
            values = {key: variable.get().strip() for key, variable in self._integration_values.items()}
            values['ocr_engine'] = self._ocr_engine_labels[self._ocr_engine_choice.get()]
            workspace.update_settings(values)
            if self._document_workspace is not None:
                self._document_workspace.settings.update(values)
                self._translation_url.set(values['translation_url'])
                self._mermaid_url.set(values['mermaid_url'])
            messagebox.showinfo('設定已儲存', '服務連線設定已儲存。', parent=self.root)
        except Exception as exc:
            logging.exception('Failed to save service settings')
            messagebox.showerror('設定未儲存', str(exc), parent=self.root)
        finally:
            workspace.close()

    def _show_document_tool(self, mode=None):
        if not mode:
            self._document_tools_panel.place_forget()
            return
        self._show_office_panel()
        for frame in (self._translation_tool_panel, self._mermaid_tool_panel, self._chat_tool_panel, self._ocr_tool_panel):
            frame.pack_forget()
        frame = {'translation':self._translation_tool_panel,'mermaid':self._mermaid_tool_panel,'chat':self._chat_tool_panel,'ocr':self._ocr_tool_panel}[mode]
        frame.pack(fill='both', expand=True)
        self._document_tool_title.configure(text={'translation':'文件翻譯','mermaid':'Mermaid 圖表','chat':'AI Chat','ocr':'OCR'}[mode])
        self._document_tools_panel.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._document_tools_panel.lift()
        self._set_window_mode({'translation':'翻譯','mermaid':'Mermaid','chat':'AI Chat','ocr':'OCR'}[mode]+'工作區')

    def _workspace_async(self, initial, operation, completed):
        if self._workspace_busy:
            messagebox.showinfo('工作進行中', '請等待目前的 API 工作完成。', parent=self.root)
            return
        self._workspace_busy = True
        self._workspace_active_label = initial
        self._workspace_status.set(initial)
        self.status.config(text=initial)
        logging.info('Document operation started: %s', initial)
        started = time.monotonic()
        def worker():
            try:
                result = operation()
            except Exception as exc:
                logging.exception('Document operation failed: %s after %.2f seconds', initial, time.monotonic()-started)
                self.root.after(0, lambda e=str(exc): self._workspace_finished_error(e))
            else:
                logging.info('Document operation completed: %s in %.2f seconds', initial, time.monotonic()-started)
                self.root.after(0, lambda: self._workspace_finished(completed, result))
        threading.Thread(target=worker, daemon=True).start()

    def _workspace_finished_error(self, error):
        self._workspace_busy = False
        self._workspace_status.set('失敗：' + error[:180])
        self.status.config(text='文件工作失敗：' + error[:150])
        if self._translation_progress_tab is not None and getattr(self, '_workspace_active_label', '').startswith('正在由後端'):
            self._translation_progress_text.set('翻譯未完成：\n' + error[:1000])
            self.tabs.tab(self._translation_progress_tab, text='翻譯失敗')
        if self._ocr_progress_tab is not None and getattr(self, '_workspace_active_label', '').startswith('正在執行 OCR'):
            self._ocr_progress_text.set('OCR 未完成：\n' + error[:1000])
            self.tabs.tab(self._ocr_progress_tab, text='OCR 失敗')
        messagebox.showerror('文件工作失敗', error, parent=self.root)

    def _workspace_finished(self, callback, result):
        self._workspace_busy = False
        callback(result)

    def _translate_workspace_document(self):
        if self._workspace_busy:
            messagebox.showinfo('工作進行中', '請等待目前的 API 工作完成。', parent=self.root)
            return
        source = self.active if self.active in self.files else self._active_office_path
        selected = self.tabs.select()
        if source in self.files and str(self.files[source]['tab']) != selected:
            source = None
        if source in self.office_files and str(self.office_files[source]['tab']) != selected:
            source = None
        if not source:
            messagebox.showwarning('沒有來源文件', '請先開啟 PDF 或 Office 文件。', parent=self.root)
            return
        workspace = self._ensure_integrated_workspace(source)
        url, target, mode = self._translation_url.get(), self._translation_target.get(), self._translation_mode.get()
        if self._translation_progress_tab is not None:
            self.tabs.forget(self._translation_progress_tab)
            self._translation_progress_panel.destroy()
        progress = ttk.Frame(self.tabs)
        self._translation_progress_tab = str(progress)
        self._translation_progress_text = tk.StringVar(value=f'正在翻譯 {os.path.basename(source)} → {target}\n請稍候，原始檔不會覆寫。')
        self._translation_progress_panel = tk.Frame(self._plugin_viewer, bg=THEME_PALETTES[self.theme_choice.get()]['panel'])
        ttk.Label(self._translation_progress_panel, textvariable=self._translation_progress_text, wraplength=700).pack(pady=50, padx=25)
        self.tabs.add(progress, text='翻譯處理中…')
        self.tabs.select(progress)
        def operation():
            workspace.update_settings({'translation_url': url})
            workspace.start_translation(target, mode=mode)
            deadline = time.monotonic() + 1200
            while time.monotonic() < deadline:
                state = workspace.translation_status()
                if state.get('status') == 'completed':
                    return workspace.download_translation()
                if state.get('status') == 'failed':
                    raise RuntimeError(str(state.get('error') or '翻譯後端回報失敗'))
                time.sleep(1.7)
            raise TimeoutError('翻譯等待超過 20 分鐘')
        self._workspace_async('正在由後端 API 保留原格式翻譯…', operation,
                              self._accept_workspace_translation)

    def _translate_current_to(self, language):
        self._translation_target.set(language)
        self._translate_workspace_document()

    def _show_translation_menu(self):
        """Offer the same language choices from every translation entry point."""
        source = self.active if self.active in self.files else self._active_office_path
        if not source:
            messagebox.showwarning('翻譯', '請先選取要翻譯的文件分頁。', parent=self.root)
            return
        menu = tk.Menu(self.root, tearoff=False)
        for language in ('繁體中文', '英文', '日文', '法文', '簡體中文'):
            menu.add_command(label=f'翻譯目前文件 → {language}',
                             command=lambda target=language: self._translate_current_to(target))
        try:
            x = self.root.winfo_pointerx()
            y = self.root.winfo_pointery()
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _accept_workspace_translation(self, result):
        try:
            workspace = self._document_workspace
            source = (workspace.current if result.get('type') == '.pdf' or not result.get('office')
                      else workspace.artifacts[result['file']])
            suffix = Path(source).suffix
            target = os.path.join(self.editor_cache.name, 'translated_' + uuid.uuid4().hex + suffix)
            shutil.copy2(source, target)
            if self._translation_progress_tab is not None:
                self.tabs.forget(self._translation_progress_tab)
                self._translation_progress_panel.destroy()
                self._translation_progress_tab = None
            if not self.open_document(target):
                raise RuntimeError('譯文已完成，但無法開啟結果分頁')
            self._workspace_status.set('翻譯完成；已以未簽署新分頁開啟，原稿不變。')
        except Exception as exc:
            self._workspace_finished_error(str(exc))

    def _render_workspace_mermaid(self):
        if self._workspace_busy:
            messagebox.showinfo('工作進行中', '請等待目前的 API 工作完成。', parent=self.root)
            return
        source = self._workspace_source()
        if not source:
            messagebox.showwarning('沒有來源文件', '請先開啟一份文件，再開啟 Mermaid 工作分頁。', parent=self.root)
            return
        workspace = self._ensure_integrated_workspace(source)
        text_value = self._mermaid_text.get('1.0','end-1c')
        url, kind = self._mermaid_url.get(), self._mermaid_kind.get()
        def operation():
            workspace.update_settings({'mermaid_url': url})
            workspace.mermaid_render(text_value, kind)
            return str(workspace.mermaid_preview)
        self._workspace_async('正在呼叫 Mermaid Studio API…', operation, self._show_mermaid_preview)

    def _ask_document_chat(self):
        if self._workspace_busy:
            messagebox.showinfo('AI Chat','請等待目前工作完成。',parent=self.root);return
        source=self._workspace_source()
        if not source:
            messagebox.showwarning('AI Chat','請先開啟文件。',parent=self.root);return
        workspace=self._ensure_integrated_workspace(source)
        question=self._chat_question.get('1.0','end-1c').strip()
        selection=self._chat_context.get('1.0','end-1c')
        scope='selection' if self._chat_scope.get()=='指定文字' else 'document'
        if not question:
            messagebox.showwarning('AI Chat','請輸入問題。',parent=self._chat_popup);return
        if scope=='selection' and not selection.strip():
            messagebox.showwarning('AI Chat','請輸入指定文字。',parent=self._chat_popup);return
        transcript=getattr(self,'_chat_transcript',None)
        def append_message(role, text):
            if transcript is None or not transcript.winfo_exists():return
            transcript.configure(state='normal')
            transcript.insert('end', role+'\n', 'role')
            transcript.insert('end', text+'\n\n', 'user' if role=='你' else 'assistant')
            transcript.configure(state='disabled');transcript.see('end')
        append_message('你',question)
        self._chat_question.delete('1.0','end')
        def completed(result):
            append_message('AI 助理',result['answer'] + ('\n\n（文件過長，本次僅讀取前 20,000 字）' if result.get('truncated') else ''))
            self._workspace_status.set('AI 回答完成；文件未修改。')
        self._workspace_async('AI 正在處理問題…',lambda:workspace.chat(question,selection,scope),completed)

    def _generate_mermaid_ai(self):
        source=self._workspace_source()
        if not source:
            messagebox.showwarning('Mermaid','請先開啟文件。',parent=self.root);return
        workspace=self._ensure_integrated_workspace(source)
        request=self._mermaid_text.get('1.0','end-1c').strip()
        if not request:
            messagebox.showwarning('Mermaid','請輸入圖表需求。',parent=self.root);return
        def operation():
            from document_workspace import _json, _validate_url
            base=_validate_url(workspace.settings['ai_url'])
            response=_json('POST',base.rstrip('/')+'/chat/completions',
                {'model':workspace.settings['ai_model'],'messages':[{'role':'system','content':'只輸出有效 Mermaid 程式碼，不要 Markdown 程式碼圍欄。'},
                 {'role':'user','content':request}],'temperature':0.2,'stream':False},timeout=110,
                headers={'Authorization':'Bearer '+os.environ.get('PDFQUICKSIGN_AI_API_KEY','local')})
            return response['choices'][0]['message']['content'].strip().removeprefix('```mermaid').removesuffix('```').strip()
        def completed(code):
            self._mermaid_text.delete('1.0','end');self._mermaid_text.insert('1.0',code)
            self._mermaid_kind.set('code');self._workspace_status.set('AI 已產生 Mermaid 程式碼，可編輯後預覽。')
        self._workspace_async('AI 正在產生 Mermaid…',operation,completed)

    def _export_mermaid_png(self):
        if not self._mermaid_preview_path or not os.path.isfile(self._mermaid_preview_path):
            messagebox.showinfo('Mermaid','請先產生預覽。',parent=self.root);return
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension='.png',filetypes=[('PNG 圖片','*.png')])
        if path:shutil.copy2(self._mermaid_preview_path,path)

    def _run_integrated_ocr(self, language=None):
        if self._workspace_busy:
            messagebox.showinfo('OCR','請等待目前工作完成。',parent=self.root);return
        source=self._workspace_source()
        if not source or not source.lower().endswith('.pdf'):
            messagebox.showwarning('OCR','請先開啟 PDF。',parent=self.root);return
        workspace=self._ensure_integrated_workspace(source)
        language=(language if language is not None else self._ocr_language.get()).strip()
        if not language:
            messagebox.showwarning('OCR','請輸入 OCR 語言代碼。',parent=self.root);return
        if self._ocr_progress_tab is not None:
            self.tabs.forget(self._ocr_progress_tab)
            self._ocr_progress_panel.destroy()
        progress=ttk.Frame(self.tabs)
        self._ocr_progress_tab=str(progress)
        self._ocr_progress_text=tk.StringVar(value=f'正在辨識 {os.path.basename(source)}\n請稍候，原始檔不會覆寫。')
        self._ocr_progress_panel=tk.Frame(self._plugin_viewer,bg=THEME_PALETTES[self.theme_choice.get()]['panel'])
        ttk.Label(self._ocr_progress_panel,textvariable=self._ocr_progress_text,wraplength=700).pack(pady=50,padx=25)
        self.tabs.add(progress,text='OCR 處理中…')
        self.tabs.select(progress)
        def completed(result):
            try:
                count = result.get('pages_recognized', 0)
                if not count and not result.get('layout_regions'):
                    self.tabs.forget(self._ocr_progress_tab)
                    self._ocr_progress_panel.destroy()
                    self._ocr_progress_tab = None
                    if source in self.files:
                        self.tabs.select(self.files[source]['tab'])
                    self.status.config(text='OCR 未辨識到可新增的文字。')
                    messagebox.showinfo('OCR', '未辨識到可新增的文字。文件可能已有文字層，或圖片解析度、對比度使部分文字無法辨識。', parent=self.root)
                    return
                target=os.path.join(self.editor_cache.name,'ocr_'+uuid.uuid4().hex+'.pdf')
                shutil.copy2(workspace.current,target)
                self.tabs.forget(self._ocr_progress_tab)
                self._ocr_progress_panel.destroy()
                self._ocr_progress_tab=None
                if not self.open_document(target):raise RuntimeError('OCR 完成，但無法開啟結果')
                item = self.files[os.path.abspath(target)]
                name = os.path.splitext(os.path.basename(source))[0] + '_OCR.pdf'
                item.update(unsigned_edit_document=True, signature_status='edited',
                            display_name=name, origin_path=source, suggested_save_name=name,
                            ocr_result=True)
                self.tabs.tab(item['tab'], text=self._tab_caption(name, 'edited'))
                extra = ('；AI 版面區塊 ' + str(result.get('layout_regions', 0)) + ' 個、本機文字辨識'
                         if result.get('engine') in ('mineru','paddle') else '')
                self.status.config(text=f'OCR 完成，本機新增文字 {count} 頁{extra}；請儲存結果。')
            except Exception as exc:
                logging.exception('Cannot open OCR result')
                self._workspace_finished_error(str(exc))
        engine=workspace.settings.get('ocr_engine','local')
        if engine == 'local':
            operation=lambda:workspace.ocr(language)
        else:
            self._ocr_progress_text.set('正在使用 AI PC 解析版面，再於本機辨識文字…\n原始檔不會覆寫。')
            operation=lambda:workspace.ocr(language,engine=engine)
        self._workspace_async('正在執行 OCR…',operation,completed)

    def _show_mermaid_preview(self, path):
        self._mermaid_preview_path = path
        with Image.open(path) as image:
            preview = image.convert('RGB')
            preview.thumbnail((820, 390), Image.Resampling.LANCZOS)
            self._mermaid_preview_photo = ImageTk.PhotoImage(preview, master=self.root)
        self._mermaid_preview_label.configure(image=self._mermaid_preview_photo)
        self._mermaid_pdf_button.configure(state='normal')
        self._workspace_status.set('圖表預覽完成；可建立獨立 PDF 分頁。')

    def _create_mermaid_pdf_tab(self):
        source = self._mermaid_preview_path
        if not source or not os.path.isfile(source):
            return
        target = os.path.join(self.editor_cache.name, 'Mermaid_' + uuid.uuid4().hex + '.pdf')
        with Image.open(source) as image:
            ratio = image.width / max(1, image.height)
        page_width, page_height = ((842,595) if ratio > 1.25 else (595,842))
        margin = 36
        available_w, available_h = page_width-2*margin, page_height-2*margin
        width = min(available_w, available_h*ratio)
        height = width/ratio
        x, y = (page_width-width)/2, (page_height-height)/2
        doc = _pdf_engine().open()
        try:
            page = doc.new_page(width=page_width, height=page_height)
            page.insert_image((x,y,x+width,y+height), filename=source, keep_proportion=True)
            doc.save(target, garbage=3, deflate=True)
        finally:
            doc.close()
        if self.add_file(target):
            self.status.config(text='Mermaid 已建立為未簽署 PDF 分頁；可用「跨文件頁面」拖曳複製到其他 PDF。')

    def open_document_workspace(self):
        """Open translation and Mermaid as tabs in the existing main workspace."""
        source=(self.active if self.active in self.files else self._active_office_path)
        if not source or not os.path.isfile(source):
            messagebox.showwarning('文件工作區','請先開啟 PDF 或 Office 文件。',parent=self.root)
            return False
        self._ensure_integrated_workspace(source)
        self._show_document_tool('translation')
        self.status.config(text='翻譯目前文件；原稿不覆寫。')
        return True

    def open_document_tool(self,mode):
        if mode == 'mermaid':
            from plugin_host import discover_plugins
            specs, errors = discover_plugins(self._plugin_root())
            spec = next ( (item for item in specs if item.id == 'mermaid-studio'), None)
            if spec is None:
                messagebox.showerror('Mermaid 外掛', '找不到 Mermaid 外掛。' + ('\n' + '\n'.join(errors) if errors else ''), parent=self.root)
                return False
            self._open_plugin(spec)
            return True
        source=self._workspace_source()
        if not source:
            messagebox.showwarning('文件工具','請先開啟 PDF 或 Office 文件。',parent=self.root)
            return False
        self._ensure_integrated_workspace(source)
        if mode=='ocr':
            from pdf_editor_advanced import bundled_tessdata
            if not bundled_tessdata():
                messagebox.showerror('OCR 無法開始', '找不到隨程式提供的繁體中文與英文辨識資料，請重新安裝完整版本。', parent=self.root)
                return False
            self._run_integrated_ocr('chi_tra+eng')
            return True
        if mode=='chat':
            self._open_chat_popup()
            return True
        if mode=='mermaid':
            self._ensure_document_tool_tabs()
            tab=next(tab for tab,value in self._document_tool_tabs.items() if value==mode)
            self.tabs.select(tab)
        self._show_document_tool(mode)
        return True

    def _open_chat_popup(self):
        existing=getattr(self,'_chat_popup',None)
        if existing is not None and existing.winfo_exists():
            existing.lift();return
        popup=tk.Toplevel(self.root)
        self._chat_popup=popup
        popup.title('AI Chat｜目前文件')
        _center_child_window(popup,self.root,760,660)
        popup.minsize(560,480)
        popup.transient(self.root)
        palette=THEME_PALETTES.get(self.theme_choice.get(),THEME_PALETTES['清爽藍'])
        popup.configure(bg=palette['shell'])
        header=tk.Frame(popup,bg=palette['toolbar'])
        header.pack(fill='x')
        tk.Label(header,text='✦  AI 文件助理',bg=palette['toolbar'],fg=palette['text'],
                 font=('Microsoft JhengHei UI',15,'bold')).pack(anchor='w',padx=16,pady=(12,2))
        tk.Label(header,text='依據目前文件或指定文字回答；每次問題獨立送出',bg=palette['toolbar'],fg=palette['subtle'],
                 font=('Microsoft JhengHei UI',9)).pack(anchor='w',padx=16,pady=(0,10))
        options=tk.Frame(popup,bg=palette['shell']);options.pack(fill='x',padx=14,pady=(9,4))
        tk.Label(options,text='資料範圍',bg=palette['shell'],fg=palette['text']).pack(side='left',padx=(0,8))
        self._chat_scope=tk.StringVar(value='目前文件')
        ttk.Combobox(options,textvariable=self._chat_scope,state='readonly',
                     values=('目前文件','指定文字'),width=16).pack(side='left')
        context_frame=tk.Frame(popup,bg=palette['shell'])
        tk.Label(context_frame,text='指定文字',bg=palette['shell'],fg=palette['text']).pack(anchor='w')
        self._chat_context=tk.Text(context_frame,height=4,wrap='word',bg=palette['input'],fg=palette['text'],insertbackground=palette['text'])
        self._chat_context.pack(fill='x')
        def update_scope(*_):
            if self._chat_scope.get()=='指定文字':context_frame.pack(fill='x',padx=14,before=conversation)
            else:context_frame.pack_forget()
        conversation=tk.Frame(popup,bg=palette['shell']);conversation.pack(fill='both',expand=True,padx=14,pady=5)
        self._chat_transcript=tk.Text(conversation,wrap='word',state='disabled',bg=palette['panel'],fg=palette['text'],
                                      relief='flat',padx=16,pady=12,font=('Microsoft JhengHei UI',10))
        scrollbar=ttk.Scrollbar(conversation,command=self._chat_transcript.yview)
        self._chat_transcript.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right',fill='y');self._chat_transcript.pack(fill='both',expand=True)
        self._chat_transcript.tag_configure('role',foreground=palette['accent'],font=('Microsoft JhengHei UI',10,'bold'),spacing1=8)
        self._chat_transcript.tag_configure('user',foreground=palette['text'],lmargin1=18,lmargin2=18,spacing3=8)
        self._chat_transcript.tag_configure('assistant',foreground=palette['text'],lmargin1=4,lmargin2=4,spacing3=10)
        composer=tk.Frame(popup,bg=palette['shell']);composer.pack(fill='x',padx=14,pady=(4,12))
        self._chat_question=tk.Text(composer,height=3,wrap='word',bg=palette['input'],fg=palette['text'],insertbackground=palette['text'])
        self._chat_question.pack(side='left',fill='x',expand=True)
        ttk.Button(composer,text='送出',command=self._ask_document_chat).pack(side='right',padx=(8,0))
        self._chat_question.bind('<Control-Return>',lambda _e:(self._ask_document_chat(),'break')[1])
        self._chat_scope.trace_add('write',update_scope)
        def close_chat():
            if self._workspace_busy:
                messagebox.showinfo('AI Chat','請等待目前工作完成後再關閉。',parent=popup);return
            popup.destroy()
        popup.protocol('WM_DELETE_WINDOW',close_chat)

    def open_advanced_document_workspace(self):
        """Retain the isolated OCR/AI workspace for tools not yet embedded."""
        return self.open_document_tool('chat')
        source=(self.active if self.active in self.files else self._active_office_path)
        if not source or not os.path.isfile(source):
            messagebox.showwarning('文件工作區','請先開啟 PDF 或 Office 文件。',parent=self.root)
            return False
        handoff=os.path.join(self.editor_cache.name,
             'workspace_'+uuid.uuid4().hex+'.pdf')
        if getattr(sys,'frozen',False):
            command=[sys.executable,'--document-workspace','--source',source,'--handoff',handoff]
        else:
            command=[sys.executable,os.path.join(os.path.dirname(__file__),'launcher.py'),
                     '--document-workspace','--source',source,'--handoff',handoff]
        try:
            process=subprocess.Popen(command,close_fds=True)
        except OSError as exc:
            messagebox.showerror('無法開啟文件工作區',str(exc),parent=self.root)
            return False
        self.status.config(text='已開啟翻譯／OCR／AI 文件工作區；原稿不會被覆寫。')
        ready=os.path.splitext(handoff)[0]+'.ready'

        def collect():
            if os.path.isfile(ready) and os.path.isfile(handoff):
                try:os.unlink(ready)
                except OSError:pass
                if self.add_file(handoff):
                    self.status.config(text='文件工作區的未簽署結果已載入新分頁。')
                return
            if process.poll() is None:
                self.root.after(800,collect)
        self.root.after(800,collect)
        return True

    def _materialize_page_revision(self,path,data,display_name):
        """Replace one open tab with an unsigned private page-layout revision."""
        previous=self.files[path]
        target=os.path.join(self.editor_cache.name,
              'pages_'+uuid.uuid4().hex+'.pdf')
        with open(target,'xb') as stream:
            stream.write(data)
        doc=_pdf_engine().open(target)
        revision={'doc':doc,'page':min(previous.get('page',0),len(doc)-1),
                  'positions':{},'selected':{},'tab':previous['tab'],'saved':False,
                  'rotation_dirty':False,'unsigned_edit_document':True,
                  'signature_status':'edited','display_name':display_name,
                  'origin_path':previous.get('origin_path', path)}
        self.files[target]=revision
        del self.files[path]
        if self.active==path:self.active=target
        if self._plugin_last_document==path:self._plugin_last_document=target
        previous['doc'].close()
        self.tabs.tab(revision['tab'],text=self._tab_caption(display_name,'edited'))
        return target

    def _transfer_open_pdf_page(self,source,target,page,target_index,cut=False):
        if source==target:raise ValueError('來源與目的文件必須不同')
        if source not in self.files or target not in self.files:
            raise ValueError('文件已關閉，請重新選擇')
        source_item,target_item=self.files[source],self.files[target]
        if source_item.get('signature_status')=='signed' or target_item.get('signature_status')=='signed':
            raise ValueError('已簽署文件不可重組頁面；請使用未簽署原稿')
        if any(source_item['positions'].values()) or any(target_item['positions'].values()):
            raise ValueError('請先移除尚未儲存的可見簽名，再整理頁面')
        page=int(page);target_index=int(target_index)
        if not 0<=page<len(source_item['doc']):raise ValueError('來源頁碼已失效')
        if cut and len(source_item['doc'])<=1:raise ValueError('來源文件至少要保留一頁')
        source_name=source_item.get('display_name',os.path.basename(source))
        target_name=target_item.get('display_name',os.path.basename(target))
        source_before=source_item['doc'].tobytes(garbage=0,deflate=True)
        target_before=target_item['doc'].tobytes(garbage=0,deflate=True)
        try:
            target_index=max(0,min(target_index,len(target_item['doc'])))
            target_item['doc'].insert_pdf(source_item['doc'],from_page=page,to_page=page,
                                          start_at=target_index)
            if cut:source_item['doc'].delete_page(page)
            target_data=target_item['doc'].tobytes(garbage=3,deflate=True)
            source_data=(source_item['doc'].tobytes(garbage=3,deflate=True) if cut else None)
        except Exception:
            source_item['doc'].close();target_item['doc'].close()
            source_item['doc']=_pdf_engine().open(stream=source_before,filetype='pdf')
            target_item['doc']=_pdf_engine().open(stream=target_before,filetype='pdf')
            raise
        new_target=self._materialize_page_revision(target,target_data,target_name)
        new_source=(self._materialize_page_revision(source,source_data,source_name)
                    if cut else source)
        self.render()
        return new_source,new_target

    def open_page_transfer(self):
        """Drag a page between two open, unsigned PDFs; source files stay intact."""
        if self._pdf_editor is not None:
            messagebox.showwarning('跨文件頁面整理','請先套用或放棄目前 PDF 編輯。',parent=self.root)
            return
        if len(self.files)<2:
            messagebox.showinfo('跨文件頁面整理','請先開啟至少兩份 PDF。',parent=self.root)
            return
        win=tk.Toplevel(self.root);win.title('跨文件頁面整理｜拖曳複製或剪下')
        _center_child_window(win,self.root,760,520);win.transient(self.root)
        mode=tk.StringVar(value='copy');source_var=tk.StringVar();target_var=tk.StringVar()
        top=tk.Frame(win);top.pack(fill='x',padx=10,pady=8)
        ttk.Radiobutton(top,text='拖曳＝複製',variable=mode,value='copy').pack(side='left')
        ttk.Radiobutton(top,text='拖曳＝剪下',variable=mode,value='cut').pack(side='left',padx=8)
        body=tk.Frame(win);body.pack(fill='both',expand=True,padx=10,pady=(0,8))
        body.grid_columnconfigure(0,weight=1);body.grid_columnconfigure(1,weight=1)
        body.grid_rowconfigure(1,weight=1)
        left_combo=ttk.Combobox(body,textvariable=source_var,state='readonly')
        right_combo=ttk.Combobox(body,textvariable=target_var,state='readonly')
        left_combo.grid(row=0,column=0,sticky='ew',padx=(0,6),pady=4)
        right_combo.grid(row=0,column=1,sticky='ew',padx=(6,0),pady=4)
        left=tk.Listbox(body,selectmode='browse',activestyle='none',exportselection=False)
        right=tk.Listbox(body,selectmode='browse',activestyle='none',exportselection=False)
        left.grid(row=1,column=0,sticky='nsew',padx=(0,6));right.grid(row=1,column=1,sticky='nsew',padx=(6,0))
        state={'paths':{},'drag':None}
        drag_message=tk.StringVar(value='左右皆可拖曳頁面；選取頁面後也可刪除。')
        drag_ghost=tk.Label(win,text='',bg='#2865a0',fg='white',padx=10,pady=5,relief='solid',borderwidth=1)

        def reload_choices(select_paths=None):
            paths=list(self.files)
            labels=[];state['paths'].clear()
            for number,path in enumerate(paths,1):
                label=f"{number}. {self.files[path].get('display_name') or os.path.basename(path)}"
                labels.append(label);state['paths'][label]=path
            left_combo.configure(values=labels);right_combo.configure(values=labels)
            if select_paths:
                wanted=[]
                for path in select_paths:
                    wanted.append(next((label for label,p in state['paths'].items() if p==path),''))
                source_var.set(wanted[0]);target_var.set(wanted[1])
            else:
                source_var.set(labels[0]);target_var.set(labels[1])
            refresh_lists()

        def refresh_lists(event=None):
            left.delete(0,'end');right.delete(0,'end')
            sp=state['paths'].get(source_var.get());tp=state['paths'].get(target_var.get())
            if sp in self.files:
                for n in range(len(self.files[sp]['doc'])):left.insert('end',f'第 {n+1} 頁')
            if tp in self.files:
                for n in range(len(self.files[tp]['doc'])):right.insert('end',f'第 {n+1} 頁')
            left.insert('end','〔拖到這裡附加〕')
            right.insert('end','〔拖到這裡附加〕')

        def transfer(page,index,reverse=False):
            sp=state['paths'].get(source_var.get());tp=state['paths'].get(target_var.get())
            try:
                if reverse:
                    new_tp,new_sp=self._transfer_open_pdf_page(tp,sp,page,index,cut=mode.get()=='cut')
                else:
                    new_sp,new_tp=self._transfer_open_pdf_page(sp,tp,page,index,cut=mode.get()=='cut')
                reload_choices((new_sp,new_tp))
                self.status.config(text='頁面已'+('剪下移動' if mode.get()=='cut' else '複製')+
                                        '到另一份未簽署 PDF；原始檔未覆寫。')
            except Exception as exc:
                messagebox.showerror('頁面整理未完成',str(exc),parent=win)

        def drag_start(event):
            widget=event.widget
            index=widget.nearest(event.y)
            state['drag']=(widget,index) if 0<=index<widget.size()-1 else None
            if state['drag']:
                drag_ghost.configure(text=f"{'複製' if mode.get()=='copy' else '移動'} 第 {index+1} 頁")
                drag_message.set('拖曳至另一側的目標位置，放開後套用。')

        def drag_motion(event):
            drag=state.get('drag')
            if not drag:return
            drag_ghost.place(x=event.x_root-win.winfo_rootx()+12,y=event.y_root-win.winfo_rooty()+12)
            drag_ghost.lift()
            widget=right if drag[0] is left else left
            x,y=event.x_root,event.y_root
            if widget.winfo_rootx()<=x<widget.winfo_rootx()+widget.winfo_width() and widget.winfo_rooty()<=y<widget.winfo_rooty()+widget.winfo_height():
                index=min(widget.nearest(y-widget.winfo_rooty()),widget.size()-1)
                widget.selection_clear(0,'end');widget.selection_set(index)
                drag_message.set('放開以'+('複製' if mode.get()=='copy' else '移動')+f'至第 {index+1} 頁之前。')

        def drag_end(event):
            drag=state.pop('drag',None)
            drag_ghost.place_forget()
            drag_message.set('左右皆可拖曳頁面；選取頁面後也可刪除。')
            if drag is None:return
            source_widget,page=drag
            widget=win.winfo_containing(event.x_root,event.y_root)
            if widget in (left, right):
                target_idx = min(widget.nearest(event.y_root - widget.winfo_rooty()), widget.size() - 1)
                if widget != source_widget:
                    transfer(page, target_idx, reverse=source_widget == right)
                else:
                    # Same-list vertical drag: reorder pages up/down within the same PDF
                    var = source_var if source_widget is left else target_var
                    path = state['paths'].get(var.get())
                    if path in self.files:
                        item = self.files[path]
                        max_idx = len(item['doc']) - 1
                        dest = min(target_idx, max_idx)
                        if dest != page:
                            try:
                                if item.get('signature_status') == 'signed' or any(item['positions'].values()):
                                    raise ValueError('已簽署或含未儲存簽名的文件不可重新排序頁面')
                                doc = _pdf_engine().open(stream=item['doc'].tobytes(), filetype='pdf')
                                try:
                                    doc.move_page(page, dest)
                                    data = doc.tobytes(garbage=3, deflate=True)
                                finally:
                                    doc.close()
                                new_path = self._materialize_page_revision(
                                    path, data, item.get('display_name', os.path.basename(path)))
                                sp = state['paths'].get(source_var.get())
                                tp = state['paths'].get(target_var.get())
                                reload_choices((new_path if sp == path else sp, new_path if tp == path else tp))
                                self.render()
                                self.status.config(text=f'已將第 {page+1} 頁移至第 {dest+1} 頁；原始檔未覆寫。')
                            except Exception as exc:
                                messagebox.showerror('頁面排序未完成', str(exc), parent=win)

        def delete_page(widget, variable):
            selected=widget.curselection()
            path=state['paths'].get(variable.get())
            if not selected or path not in self.files or selected[0]>=widget.size()-1:
                messagebox.showinfo('刪除頁面','請先選取要刪除的頁面。',parent=win);return
            item=self.files[path]
            if item.get('signature_status')=='signed' or any(item['positions'].values()):
                messagebox.showerror('無法刪除','已簽署文件或含未儲存簽名的文件不可刪頁。',parent=win);return
            if len(item['doc'])<=1:
                messagebox.showerror('無法刪除','文件至少要保留一頁。',parent=win);return
            if not messagebox.askyesno('刪除頁面',f'確定刪除第 {selected[0]+1} 頁？原始檔不會覆寫。',parent=win):return
            try:
                doc=_pdf_engine().open(stream=item['doc'].tobytes(),filetype='pdf')
                try:
                    doc.delete_page(selected[0]); data=doc.tobytes(garbage=3,deflate=True)
                finally:doc.close()
                new_path=self._materialize_page_revision(path,data,item.get('display_name',os.path.basename(path)))
                sp=state['paths'].get(source_var.get());tp=state['paths'].get(target_var.get())
                reload_choices((new_path if sp==path else sp,new_path if tp==path else tp))
                self.render()
            except Exception as exc:messagebox.showerror('刪除頁面失敗',str(exc),parent=win)

        left.bind('<ButtonPress-1>',drag_start)
        right.bind('<ButtonPress-1>',drag_start)
        left.bind('<B1-Motion>',drag_motion)
        right.bind('<B1-Motion>',drag_motion)
        win.bind('<ButtonRelease-1>',drag_end,add='+')
        left_combo.bind('<<ComboboxSelected>>',refresh_lists)
        right_combo.bind('<<ComboboxSelected>>',refresh_lists)
        footer=tk.Frame(win);footer.pack(fill='x',padx=10,pady=(0,10))
        ttk.Label(footer,textvariable=drag_message).pack(side='left')
        ttk.Button(footer,text='刪除左側選取頁',command=lambda:delete_page(left,source_var)).pack(side='left',padx=4)
        ttk.Button(footer,text='刪除右側選取頁',command=lambda:delete_page(right,target_var)).pack(side='left',padx=4)
        ttk.Button(footer,text='關閉',command=win.destroy).pack(side='right')
        reload_choices()

    def open_page_transfer_from_editor(self):
        editor=self._pdf_editor
        if editor is None:
            return self.open_page_transfer()
        if editor.session.dirty:
            if not messagebox.askyesno('跨文件頁面整理',
                    '要先將目前 PDF 編輯套用到分頁，再開啟跨文件頁面整理嗎？',
                    parent=self.root):
                return
            if not editor.save_for_signing():return
        else:
            if not editor.close():return
        self.root.after_idle(self.open_page_transfer)

    def open_output(self):
        """Frequent action: open the output directory, not the folder chooser."""
        value = self.output_dir.get().strip()
        if not value:
            messagebox.showwarning('輸出資料夾未設定', '請先設定輸出資料夾。')
            return
        path = os.path.abspath(os.path.expanduser(value))
        try:
            os.makedirs(path, exist_ok=True)
            if os.name == 'nt':
                os.startfile(path)
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', path])
            else:
                subprocess.Popen(['xdg-open', path])
        except (OSError, ValueError) as exc:
            messagebox.showerror('無法開啟資料夾', f'{path}\n{exc}')

    def open_log_folder(self):
        path = diagnostic_log_directory()
        try:
            path.mkdir(parents=True, exist_ok=True)
            if os.name == 'nt':
                os.startfile(str(path))
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', str(path)])
            else:
                subprocess.Popen(['xdg-open', str(path)])
        except (OSError, ValueError) as exc:
            messagebox.showerror('無法開啟 Log 資料夾', f'{path}\n{exc}', parent=self.root)

    def _profile_fields(self):
        return ('signature_path', 'width_mm', 'stamp_kind', 'stamp_text', 'stamp_color',
                'date_enabled', 'date_auto', 'date_value', 'date_font_size', 'date_dx', 'date_dy')

    @staticmethod
    def _kind_fields():
        # These values describe the artwork geometry, so each stamp type keeps
        # its own copy inside a Profile.
        return ('stamp_color', 'date_enabled', 'date_dx', 'date_dy')

    def _default_kind_settings(self, spec):
        enabled = bool(spec.get('date_enabled', True))
        vertical = int(spec.get('rotation', 0)) in (90, 270)
        image_dx, image_dy = ((7.0, 38.0) if vertical else (12.0, 6.0))
        return {
            'image': {'stamp_color': '#202020', 'date_enabled': enabled,
                      'date_dx': image_dx, 'date_dy': image_dy},
            'text': {'stamp_color': '#202020', 'date_enabled': enabled,
                     'date_dx': 0.0, 'date_dy': 6.0},
            'hybrid': {'stamp_color': '#202020', 'date_enabled': enabled,
                       'date_dx': 0.0, 'date_dy': 6.0},
            'rect': {'stamp_color': '#B3262D', 'date_enabled': enabled,
                     'date_dx': 0.0, 'date_dy': 6.0},
            'round': {'stamp_color': '#B3262D', 'date_enabled': enabled,
                      'date_dx': 0.0, 'date_dy': 6.0},
            'round_date': {'stamp_color': '#B3262D', 'date_enabled': True,
                           'date_dx': 0.0, 'date_dy': 0.0},
            'check': {'stamp_color': '#167A4B', 'date_enabled': enabled,
                      'date_dx': 0.0, 'date_dy': 0.0},
            'cross': {'stamp_color': '#B3262D', 'date_enabled': enabled,
                      'date_dx': 0.0, 'date_dy': 0.0},
        }

    def _capture_profile(self):
        return {key: getattr(self, key).get() for key in self._profile_fields()}

    def _default_profiles(self):
        base = self._capture_profile()
        # Two distinct stamp orientations need distinct date anchors.  The
        # offsets are in PDF points relative to the *oriented* image's upper
        # left, not the source PNG before rotation.  Existing saved profile
        # offsets always take precedence over these first-run suggestions.
        profiles = {'橫簽': dict(base, rotation=0, base_width_mm=base['width_mm']),
                    '直簽': dict(base, rotation=90, width_mm=18.0,
                                base_width_mm=18.0, date_dx=7.0, date_dy=38.0)}
        for spec in profiles.values():
            spec['kind_settings'] = self._default_kind_settings(spec)
        return profiles

    def _profile_spec(self, name=None):
        key = name or self.profile_choice.get()
        return self.profiles.get(key) or self.profiles.get('橫簽') or dict(self._capture_profile(), rotation=0)

    def _valid_profile(self, raw, fallback):
        """Ignore corrupt/old profile keys without risking GUI startup."""
        import math
        if not isinstance(raw, dict):
            return dict(fallback)
        clean = dict(fallback)
        if isinstance(raw.get('stamp_kind'), str) and raw['stamp_kind'] in self._stamp_kind_labels():
            clean['stamp_kind'] = raw['stamp_kind']
        if isinstance(raw.get('stamp_text'), str):
            clean['stamp_text'] = raw['stamp_text'][:80]
        if isinstance(raw.get('stamp_color'), str) and re.fullmatch(r'#[0-9A-Fa-f]{6}', raw['stamp_color']):
            clean['stamp_color'] = raw['stamp_color']
        # Missing on older versions: anchor the original size to preserve layout.
        clean['base_width_mm'] = raw.get('base_width_mm', raw.get('width_mm', clean['width_mm']))
        try:
            clean['base_width_mm'] = float(clean['base_width_mm'])
            if not math.isfinite(clean['base_width_mm']) or not 10 <= clean['base_width_mm'] <= 120:
                raise ValueError('invalid base width')
        except (ValueError, TypeError, OverflowError):
            clean['base_width_mm'] = float(clean['width_mm'])
        if isinstance(raw.get('signature_path'), str):
            clean['signature_path'] = raw['signature_path'][:4096]
        if raw.get('rotation') in (0, 90, 180, 270):
            clean['rotation'] = raw['rotation']
        for key in ('date_enabled', 'date_auto'):
            if isinstance(raw.get(key), bool):
                clean[key] = raw[key]
        if isinstance(raw.get('date_value'), str) and len(raw['date_value']) <= 40:
            clean['date_value'] = raw['date_value']
        for key, low, high in (('width_mm', 10, 120), ('date_dx', -300, 300),
                                ('date_dy', -300, 300), ('date_font_size', 7, 36)):
            try:
                value = raw.get(key)
                if isinstance(value, bool): continue
                value = float(value)
                if math.isfinite(value) and low <= value <= high:
                    clean[key] = int(value) if key == 'date_font_size' else value
            except (ValueError, TypeError, OverflowError):
                pass
        defaults = self._default_kind_settings(clean)
        saved_kinds = raw.get('kind_settings')
        if isinstance(saved_kinds, dict):
            for kind, saved in saved_kinds.items():
                if kind not in defaults or not isinstance(saved, dict):
                    continue
                color = saved.get('stamp_color')
                if isinstance(color, str) and re.fullmatch(r'#[0-9A-Fa-f]{6}', color):
                    defaults[kind]['stamp_color'] = color.upper()
                if isinstance(saved.get('date_enabled'), bool):
                    defaults[kind]['date_enabled'] = saved['date_enabled']
                for field in ('date_dx', 'date_dy'):
                    try:
                        value = saved.get(field)
                        if isinstance(value, bool):
                            continue
                        value = float(value)
                        if math.isfinite(value) and -300 <= value <= 300:
                            defaults[kind][field] = value
                    except (ValueError, TypeError, OverflowError):
                        pass
        else:
            # Upgrade old Profiles without changing the currently selected
            # stamp's appearance.
            selected = clean.get('stamp_kind', 'image')
            defaults[selected].update({field: clean[field] for field in self._kind_fields()})
        clean['kind_settings'] = defaults
        selected = clean.get('stamp_kind', 'image')
        for field in self._kind_fields():
            clean[field] = defaults[selected][field]
        return clean

    def _apply_profile(self, name):
        if name not in self.profiles:
            return
        self._applying_profile = True
        try:
            self.profile_choice.set(name)
            info = self.profiles[name]
            for field in self._profile_fields():
                value = info[field]
                if field == 'date_value' and info.get('date_auto', True):
                    value = datetime.date.today().strftime('%Y/%m/%d')
                getattr(self, field).set(value)
            self.restore_signature()
            if hasattr(self, 'stamp_kind_combo'):
                self.stamp_kind_label.set(self._stamp_kind_labels().get(info.get('stamp_kind','image'), '圖片簽名'))
            if hasattr(self, 'rotation_combo'):
                self._update_rotation_combo()
        finally:
            self._applying_profile = False
        if hasattr(self, 'canvas'):
            self.render()

    def _update_rotation_combo(self):
        value = int(self._profile_spec().get('rotation', 0))
        self.rotation_combo.current({0: 0, 90: 1, 270: 2, 180: 3}[value])

    def _on_rotation_change(self, event=None):
        rotation = (0, 90, 270, 180)[self.rotation_combo.current()]
        self.profiles[self.profile_choice.get()]['rotation'] = rotation
        self.restore_signature()
        self._profile_edited()

    def _on_profile_select(self, event=None):
        self._apply_profile(self.profile_choice.get())
        if event is not None:
            self._placement_armed = True
        self.setting_changed('profile_switch')

    def _profile_edited(self):
        """A profile edit updates only stamps placed with that profile."""
        current = self.profile_choice.get()
        for path, item in self.files.items():
            if any(stamp.get('profile', '橫簽') == current
                   for stamps in item['positions'].values()
                   for stamp in (stamps if isinstance(stamps, list) else [stamps])):
                item['saved'] = False
                if not self.dragging:
                    self._schedule_autosave(path)
        self.setting_changed('profile_switch')

    def _refresh_profile_choices(self):
        # Keep both the main toolbar and the date settings panel in sync.
        for name in ('profile_combo', 'date_profile_combo'):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.configure(values=tuple(self.profiles))

    def add_profile(self):
        if len(self.profiles) >= 20:
            messagebox.showwarning('Profile 上限', '最多可建立 20 組簽名 Profile。')
            return
        name = simpledialog.askstring('新增簽名 Profile', '輸入 Profile 名稱：', parent=self.root)
        if name is None: return
        name = name.strip()
        if not name or len(name) > 24 or name in self.profiles:
            messagebox.showwarning('Profile 名稱', '請輸入不重複、1～24 字的名稱。')
            return
        self.profiles[name] = dict(self._profile_spec())
        self.profiles[name]['kind_settings'] = {
            kind: dict(values) for kind, values in
            self._profile_spec().get('kind_settings', {}).items()
        }
        self._refresh_profile_choices()
        self._apply_profile(name)
        self.setting_changed('profile_switch')

    def delete_profile(self):
        name = self.profile_choice.get()
        if name in ('橫簽', '直簽'):
            messagebox.showinfo('內建 Profile', '橫簽與直簽為固定快速切換設定，不能刪除。')
            return
        if any(stamp.get('profile', '橫簽') == name
               for item in self.files.values() for stamps in item['positions'].values()
               for stamp in (stamps if isinstance(stamps, list) else [stamps])):
            messagebox.showwarning('Profile 正在使用', '目前開啟的 PDF 還有此 Profile 的簽名，請先刪除簽名。')
            return
        if not messagebox.askyesno('刪除 Profile', f'確定刪除「{name}」？只刪除設定，不刪除 PNG 圖片。', parent=self.root):
            return
        self.profiles.pop(name)
        self._refresh_profile_choices()
        self._apply_profile('橫簽')
        self.setting_changed('profile_switch')

    @staticmethod
    def _stamp_kind_labels():
        return {'image':'圖片簽名', 'text':'純文字', 'hybrid':'圖片＋文字',
                'rect':'原子章（長方形）', 'round':'圓形章',
                'round_date':'圓形日期章', 'check':'打勾', 'cross':'打叉'}

    def _change_stamp_kind(self, event=None):
        label = self.stamp_kind_label.get()
        for key, value in self._stamp_kind_labels().items():
            if label == value:
                profile = self.profiles.get(self.profile_choice.get())
                if profile is None:
                    return
                settings = profile.setdefault('kind_settings', self._default_kind_settings(profile))
                previous = self.stamp_kind.get()
                settings.setdefault(previous, self._default_kind_settings(profile)[previous])
                settings[previous].update(
                    {field: getattr(self, field).get() for field in self._kind_fields()})
                target = settings.setdefault(key, self._default_kind_settings(profile)[key])
                self._applying_profile = True
                try:
                    self.stamp_kind.set(key)
                    for field in self._kind_fields():
                        getattr(self, field).set(target[field])
                    profile['stamp_kind'] = key
                    for field in self._kind_fields():
                        profile[field] = target[field]
                finally:
                    self._applying_profile = False
                self.restore_signature()
                if self._placement_armed:
                    self._set_active_placement_tool(key)
                self._profile_edited()
                return

    @staticmethod
    def _profile_scale(spec):
        base = max(0.01, float(spec.get('base_width_mm') or spec['width_mm']))
        return float(spec['width_mm']) / base

    @staticmethod
    def _stamp_ink(spec):
        value = str(spec.get('stamp_color', '#202020'))
        return value if re.fullmatch(r'#[0-9A-Fa-f]{6}', value) else '#202020'

    def _refresh_stamp_color_preview(self, *_):
        preview = getattr(self, 'stamp_color_preview', None)
        if preview is not None:
            try:
                preview.configure(bg=self._stamp_ink({'stamp_color':self.stamp_color.get()}))
            except tk.TclError:
                pass

    def pick_stamp_color(self):
        initial = self._stamp_ink({'stamp_color':self.stamp_color.get()})
        _rgb, color = colorchooser.askcolor(
            color=initial, title='選擇文字與印章顏色', parent=self.root)
        if color:
            self.stamp_color.set(color.upper())

    def reset_stamp_kind_appearance(self):
        kind = self.stamp_kind.get()
        defaults = self._default_kind_settings(self._profile_spec()).get(kind)
        if defaults is None:
            return
        for field in self._kind_fields():
            getattr(self, field).set(defaults[field])
        self.render()

    def _make_stamp_art(self, spec, photo):
        """Build a transparent reusable stamp. Date is a separate layer with
        a shared affine size factor to preserve the existing drag-to-adjust UI.
        """
        kind = spec.get('stamp_kind', 'image')
        if kind == 'image':
            return photo
        if kind == 'hybrid' and photo is None:
            return None
        text = str(spec.get('stamp_text', '')).strip()[:80]
        ink = self._stamp_ink(spec)
        side = 760  # resize to profile width in physical PDF points
        if kind == 'rect':
            canvas = Image.new('RGBA', (side, 340), (0, 0, 0, 0))
            d = ImageDraw.Draw(canvas)
            d.rounded_rectangle((14, 14, side-14, 326), radius=20,
                                outline=ink, width=19)
            d.rounded_rectangle((39, 39, side-39, 301), radius=12,
                                outline=ink, width=5)
            self._center_stamp_text(d, text or '簽署確認', side//2, 170, 145, ink)
            return canvas
        if kind in ('round', 'round_date'):
            canvas = Image.new('RGBA', (side, side), (0, 0, 0, 0))
            d = ImageDraw.Draw(canvas)
            d.ellipse((14, 14, side-14, side-14), outline=ink, width=19)
            d.ellipse((39, 39, side-39, side-39), outline=ink, width=5)
            if kind == 'round_date':
                # Leave the center clear for the date's independently editable text.
                d.line((90, 290, side-90, 290), fill=ink, width=8)
                d.line((90, 480, side-90, 480), fill=ink, width=8)
                self._center_stamp_text(d, text or '簽署確認', side//2, 203, 90, ink)
            else:
                self._center_stamp_text(d, text or '簽署', side//2, side//2, 135, ink)
            return canvas
        if kind in ('check', 'cross'):
            canvas = Image.new('RGBA', (side, side), (0, 0, 0, 0))
            d = ImageDraw.Draw(canvas)
            width = 72
            if kind == 'check':
                d.line((95, 390, 290, 590, 665, 145), fill=ink,
                       width=width, joint='curve')
            else:
                d.line((135, 135, 625, 625), fill=ink, width=width)
                d.line((625, 135, 135, 625), fill=ink, width=width)
            return canvas
        if kind == 'text':
            canvas = Image.new('RGBA', (side, 255), (0, 0, 0, 0))
            self._center_stamp_text(ImageDraw.Draw(canvas), text or '簽署人', side//2, 125, 150, ink)
            return canvas
        if kind == 'hybrid':
            ratio = photo.height / max(1, photo.width)
            image_height = min(530, max(170, round(side * ratio)))
            caption_height = 180 if text else 0
            canvas = Image.new('RGBA', (side, image_height + caption_height), (0, 0, 0, 0))
            clipped = photo.copy()
            clipped.thumbnail((side, image_height), Image.Resampling.LANCZOS)
            canvas.paste(clipped, ((side-clipped.width)//2, (image_height-clipped.height)//2), clipped)
            if text:
                self._center_stamp_text(ImageDraw.Draw(canvas), text, side//2,
                                        image_height + caption_height//2, 120, ink)
            return canvas
        return None

    def _center_stamp_text(self, drawer, text, cx, cy, initial_size, ink):
        # Fit user text in the stamp and avoid clipping CJK glyphs.
        for size in range(initial_size, 18, -5):
            font = self._date_font(1, size)
            bounds = drawer.multiline_textbbox((0, 0), text, font=font, align='center', spacing=10)
            if bounds[2]-bounds[0] <= 670 and bounds[3]-bounds[1] <= 205:
                break
        w, h = bounds[2]-bounds[0], bounds[3]-bounds[1]
        drawer.multiline_text((round(cx-w/2-bounds[0]), round(cy-h/2-bounds[1])),
                              text, font=font, fill=ink, align='center', spacing=10)

    def _profile_image(self, name=None):
        spec = self._profile_spec(name)
        path = spec.get('signature_path', '')
        rotation = int(spec.get('rotation', 0))
        if not path or not os.path.isfile(path):
            return None
        try:
            stat = os.stat(path)
            key = (path, stat.st_mtime_ns, stat.st_size, rotation)
            cached = self._signature_cache.get(key)
            if cached is None:
                with Image.open(path) as src:
                    cached = src.convert('RGBA').copy()
                if rotation:
                    cached = cached.rotate(-rotation, expand=True)
                self._signature_cache = {key: cached, **dict(list(self._signature_cache.items())[-8:])}
            return cached
        except (OSError, ValueError, UnidentifiedImageError):
            return None

    def _stamp_profile(self, stamp):
        spec = dict(self._profile_spec(stamp.get('profile', '橫簽')))
        for field in ('stamp_kind', 'stamp_text', 'stamp_color', 'signature_path',
                      'rotation', 'date_enabled', 'date_auto', 'date_value',
                      'date_font_size', 'date_dx', 'date_dy'):
            if field in stamp:
                spec[field] = stamp[field]
        return spec

    def _stamp_image(self, stamp):
        spec = self._stamp_profile(stamp)
        kind = spec.get('stamp_kind', 'image')
        photo = self._profile_image(stamp.get('profile', '橫簽')) if kind in ('image','hybrid') else None
        if kind == 'image':
            return photo
        path = spec.get('signature_path','')
        stat = None
        if kind == 'hybrid' and path and os.path.isfile(path):
            file_stat = os.stat(path)
            stat = (file_stat.st_mtime_ns, file_stat.st_size)
        key = (stamp.get('profile'), kind, spec.get('stamp_text',''),
               spec.get('stamp_color',''), spec.get('rotation',0), path, stat)
        cached = self._stamp_art_cache.get(key)
        if cached is None:
            cached = self._make_stamp_art(spec, photo)
            if cached is not None:
                self._stamp_art_cache = {key:cached, **dict(list(self._stamp_art_cache.items())[-12:])}
        return cached

    def _stamp_width_mm(self, stamp):
        """Per-placement width overrides the default width saved in its profile."""
        info = self._stamp_profile(stamp)
        try:
            width = float(stamp.get('width_mm', info['width_mm']))
            if not math.isfinite(width) or not 10 <= width <= 120:
                raise ValueError('invalid placed stamp width')
            return width
        except (TypeError, ValueError, OverflowError):
            return float(info['width_mm'])

    def _stamp_scale(self, stamp):
        info = self._stamp_profile(stamp)
        base = max(.01, float(info.get('base_width_mm') or info['width_mm']))
        return self._stamp_width_mm(stamp) / base

    def _stamp_dims(self, stamp):
        image = self._stamp_image(stamp)
        if image is None:
            return 0, 0
        sw = self._stamp_width_mm(stamp) * 72 / 25.4
        return sw, sw * image.height / image.width

    def _stamp_date_text(self, stamp):
        spec = self._stamp_profile(stamp)
        if not spec.get('date_enabled', True):
            return ''
        return (datetime.date.today().strftime('%Y/%m/%d')
                if spec.get('date_auto', True) else spec.get('date_value', ''))

    def _date_geometry(self, stamp, scale=1.0):
        """Date position and glyph box, both tied to the stamp size ratio.

        Returns (dx_pt,dy_pt,width_pt,height_pt,font,bounds), or None.
        """
        text = self._stamp_date_text(stamp)
        if not text:
            return None
        spec = self._stamp_profile(stamp)
        ratio = self._stamp_scale(stamp)
        font = self._date_font(scale, float(spec['date_font_size']) * ratio)
        bounds = ImageDraw.Draw(Image.new('RGB', (1, 1))).textbbox((0,0), text, font=font)
        tw = max(1, bounds[2]-bounds[0]) / scale
        th = max(1, bounds[3]-bounds[1]) / scale
        if 'date_offset_x' in stamp and 'date_offset_y' in stamp:
            dx = float(stamp['date_offset_x']) * ratio
            dy = float(stamp['date_offset_y']) * ratio
            return dx, dy, tw, th, font, bounds
        dx = float(spec['date_dx']) * ratio
        dy = float(spec['date_dy']) * ratio
        sw, sh = self._stamp_dims(stamp)
        kind = spec.get('stamp_kind','image')
        if kind == 'round_date':
            dx += (sw - tw) / 2
            dy += sh * 0.51 - th / 2
        elif kind in ('text','hybrid','rect','round','check','cross'):
            dy += sh + 2 * ratio
        return dx, dy, tw, th, font, bounds

    def _set_smart_date_offset(self, stamp, page_rect, sx, sy):
        """Choose a per-placement date position that stays on the page."""
        geom = self._date_geometry(stamp)
        if not geom:
            stamp.pop('date_offset_x', None)
            stamp.pop('date_offset_y', None)
            return None
        _, _, tw, th, *_ = geom
        sw, sh = self._stamp_dims(stamp)
        ratio = self._stamp_scale(stamp)
        gap = max(2.0, 4.0 * ratio)
        kind = self._stamp_profile(stamp).get('stamp_kind', 'image')
        if kind == 'round_date':
            candidates = [((sw - tw) / 2, sh * .51 - th / 2)]
        else:
            below = ((sw - tw) / 2, sh + gap)
            right = (sw + gap, (sh - th) / 2)
            left = (-tw - gap, (sh - th) / 2)
            above = ((sw - tw) / 2, -th - gap)
            vertical = int(self._stamp_profile(stamp).get('rotation', 0)) in (90, 270)
            candidates = [right, below, left, above] if vertical else [below, right, left, above]
        x = float(sx) * page_rect.width
        y = float(sy) * page_rect.height
        chosen = next(((dx, dy) for dx, dy in candidates
                       if x + dx >= 0 and y + dy >= 0
                       and x + dx + tw <= page_rect.width
                       and y + dy + th <= page_rect.height), None)
        if chosen is None:
            dx, dy = candidates[0]
            chosen = (min(max(dx, -x), page_rect.width - x - tw),
                      min(max(dy, -y), page_rect.height - y - th))
        stamp['date_offset_x'] = float(chosen[0]) / ratio
        stamp['date_offset_y'] = float(chosen[1]) / ratio
        return self._date_geometry(stamp)

    def _date_geometry_in_page(self, stamp, page_rect, sx, sy, scale=1.0):
        geom = self._date_geometry(stamp, scale)
        if not geom:
            return None
        dx, dy, width, height, *_ = geom
        x = float(sx) * page_rect.width
        y = float(sy) * page_rect.height
        if (x + dx < 0 or y + dy < 0 or x + dx + width > page_rect.width + .01
                or y + dy + height > page_rect.height + .01):
            self._set_smart_date_offset(stamp, page_rect, sx, sy)
            geom = self._date_geometry(stamp, scale)
        return geom

    def _stamp_bounds(self, stamp):
        """Combined visible extents including date; used for page-edge clamping."""
        sw, sh = self._stamp_dims(stamp)
        box = self._date_geometry(stamp)
        if not box:
            return (0, 0, sw, sh)
        dx,dy,w,h,*_ = box
        return (min(0,dx), min(0,dy), max(sw,dx+w), max(sh,dy+h))

    def settings(self):
        return {'settings_version': 2,
                'signature_path': self.signature_path.get(), 'output_dir': self.output_dir.get(),
                'autosave_enabled': self.autosave_enabled.get(),
                'window_geometry': self.root.geometry() if self.root.state() == 'normal' else (self._saved_window_geometry or '1250x870'),
                'width_mm': self.width_mm.get(), 'date_enabled': self.date_enabled.get(),
                'date_auto': self.date_auto.get(),
                'date_value': self.date_value.get(), 'date_font_size': self.date_font_size.get(),
                'export_dpi': self.export_dpi.get(),
                'export_dpi_auto': self.export_dpi_auto.get(),
                'date_dx': self.date_dx.get(), 'date_dy': self.date_dy.get(),
                'mode': self.mode.get(), 'zoom': self.zoom, 'fit': self.fit,
                'theme': self.theme_choice.get(), 'compact_mode': self.compact_mode.get(),
                'icon_surface': self.icon_surface_choice.get(),
                'toolbar_size':self.toolbar_size_choice.get(),
                'outlook_integration_prompted': self._outlook_prompted,
                'active_profile': self.profile_choice.get(),
                'profiles': self.profiles}

    def _remember_window_geometry(self, event):
        if event.widget is self.root and self.root.state() == 'normal' and event.width >= 1120 and event.height >= 680:
            self._saved_window_geometry = self.root.geometry()

    def load_settings(self):
        """Load legacy and current settings without requiring newly added keys.

        A bad optional field must never make the program fail to start or discard
        unrelated valid settings. Do not rewrite the user's file at startup.
        """
        import math
        try:
            with open(self.config_path, 'r', encoding='utf-8') as fp:
                data = json.load(fp)
        except FileNotFoundError:
            self.profiles = self._default_profiles()
            return  # first launch: keep constructor defaults
        except (OSError, ValueError, UnicodeError) as exc:
            logging.warning('Cannot read settings; using defaults: %s', exc)
            self.profiles = self._default_profiles()
            return
        if not isinstance(data, dict):
            logging.warning('Settings root is not a JSON object; using defaults')
            self.profiles = self._default_profiles()
            return
        if isinstance(data.get('autosave_enabled'), bool):
            self.autosave_enabled.set(data['autosave_enabled'])
        import re
        geometry = data.get('window_geometry')
        if isinstance(geometry, str) and re.fullmatch(r'\d{3,5}x\d{3,5}[+-]\d{1,5}[+-]\d{1,5}', geometry):
            self._saved_window_geometry = geometry
        if isinstance(data.get('theme'), str) and data['theme'] in THEME_PALETTES:
            self.theme_choice.set(data['theme'])
        if isinstance(data.get('icon_surface'), str) and data['icon_surface'] in ICON_SURFACE_OPTIONS:
            self.icon_surface_choice.set(data['icon_surface'])
        if isinstance(data.get('toolbar_size'),str) and data['toolbar_size'] in TOOLBAR_SIZE_OPTIONS:
            self.toolbar_size_choice.set(data['toolbar_size'])
        if isinstance(data.get('compact_mode'), bool):
            self.compact_mode.set(data['compact_mode'])
        if isinstance(data.get('outlook_integration_prompted'), bool):
            self._outlook_prompted = data['outlook_integration_prompted']

        def set_if_valid(name, value):
            try:
                if name in ('output_dir', 'signature_path'):
                    if not isinstance(value, str):
                        return
                elif name == 'mode':
                    if value not in ('signature', 'date'):
                        return
                elif name in ('date_enabled', 'date_auto'):
                    if not isinstance(value, bool):
                        return
                elif name in ('width_mm', 'date_dx', 'date_dy'):
                    if isinstance(value, bool):
                        return
                    value = float(value)
                    lo, hi = {'width_mm': (10, 120),
                              'date_dx': (-300, 300),
                              'date_dy': (-300, 300)}[name]
                    if not math.isfinite(value) or not lo <= value <= hi:
                        return
                elif name == 'date_font_size':
                    if isinstance(value, bool):
                        return
                    value = int(value)
                    if not 7 <= value <= 36:
                        return
                getattr(self, name).set(value)
            except (ValueError, TypeError, OverflowError, tk.TclError) as exc:
                logging.warning('Ignored invalid setting %s: %s', name, exc)

        for name in ('output_dir', 'width_mm', 'date_enabled', 'date_auto',
                     'date_font_size', 'date_dx', 'date_dy',
                     'signature_path', 'mode'):
            if name in data:
                set_if_valid(name, data[name])

        # V6/V7/V8 saved settings do not contain export_dpi. Use 300 DPI by
        # default; V9+ persisted values can be 300 or 600 only.
        if isinstance(data.get('export_dpi_auto'), bool):
            self.export_dpi_auto.set(data['export_dpi_auto'])
        dpi = data.get('export_dpi', 300)
        try:
            if not isinstance(dpi, bool) and int(dpi) in (150, 300, 600):
                self.export_dpi.set(int(dpi))
        except (TypeError, ValueError, OverflowError, tk.TclError):
            logging.warning('Ignored invalid export_dpi in settings')

        if not self.date_auto.get() and isinstance(data.get('date_value'), str):
            self.date_value.set(data['date_value'])
        try:
            zoom = float(data.get('zoom', 1.0))
            if math.isfinite(zoom):
                self.zoom = max(0.25, min(5, zoom))
        except (TypeError, ValueError, OverflowError):
            logging.warning('Ignored invalid zoom in settings')
        if isinstance(data.get('fit', True), bool):
            self.fit = data.get('fit', True)
        # Migrate the original single-signature settings into two built-in slots.
        self.profiles = self._default_profiles()
        raw_profiles = data.get('profiles')
        if isinstance(raw_profiles, dict):
            for name, raw in list(raw_profiles.items())[:20]:
                if not isinstance(name, str) or not 1 <= len(name) <= 24:
                    continue
                fallback = self.profiles.get(name, self.profiles['橫簽'])
                self.profiles[name] = self._valid_profile(raw, fallback)
        # Version 1 wrote check/cross with dates disabled even when the Profile
        # itself had dates enabled. Upgrade that old default once; after the
        # upgraded file is saved, a user's later manual choice is preserved.
        version = data.get('settings_version', 0)
        if not isinstance(version, int) or isinstance(version, bool):
            version = 0
        if version < 2:
            for profile in self.profiles.values():
                if not profile.get('date_enabled', True):
                    continue
                kinds = profile.setdefault('kind_settings', self._default_kind_settings(profile))
                for kind in ('check', 'cross'):
                    kinds.setdefault(kind, self._default_kind_settings(profile)[kind])
                    kinds[kind]['date_enabled'] = True
                if profile.get('stamp_kind') in ('check', 'cross'):
                    profile['date_enabled'] = True
        for built_in, defaults in self._default_profiles().items():
            self.profiles.setdefault(built_in, defaults)
        selected = data.get('active_profile', '橫簽')
        self._apply_profile(selected if selected in self.profiles else '橫簽')

    def setting_changed(self, field=None, *_):
        if self._applying_profile:
            return
        profile_fields = self._profile_fields()
        field_val = None
        if field in profile_fields:
            try:
                field_val = getattr(self, field).get()
            except (tk.TclError, ValueError):
                return
            if self.profile_choice.get() in self.profiles:
                profile = self.profiles[self.profile_choice.get()]
                profile[field] = field_val
                if field in self._kind_fields():
                    kinds = profile.setdefault('kind_settings', self._default_kind_settings(profile))
                    kind = self.stamp_kind.get()
                    kinds.setdefault(kind, self._default_kind_settings(profile)[kind])
                    kinds[kind][field] = field_val
                if field in ('signature_path', 'stamp_kind', 'stamp_text', 'stamp_color'):
                    self.restore_signature()
            # Live-update the currently selected stamp on the active page so X/Y,
            # width, font size, color, text and date toggles respond immediately.
            if self.active in self.files and field in (
                    'date_dx', 'date_dy', 'date_enabled', 'date_auto', 'date_value',
                    'date_font_size', 'stamp_text', 'stamp_color', 'width_mm'):
                item = self.files[self.active]
                page = item['page']
                idx = self._selected_index(item, page)
                if idx is not None:
                    stamp = self._stamps(item, page)[idx]
                    stamp[field] = field_val
                    if field in ('date_dx', 'date_dy', 'date_enabled'):
                        stamp.pop('date_offset_x', None)
                        stamp.pop('date_offset_y', None)
                        stamp['sx'], stamp['sy'] = self._clamp_stamp(
                            item, page, (stamp['sx'], stamp['sy']), stamp=stamp)
                    item['saved'] = False
                    if not self.dragging:
                        self._schedule_autosave(self.active)
        # Persist preference changes independently from exporting the PDF.
        if self._save_timer:
            try: self.root.after_cancel(self._save_timer)
            except tk.TclError: pass
        self._save_timer = self.root.after(350, self.save_settings)
        if field in profile_fields or field in ('export_dpi', 'output_dir'):
            for path, item in self.files.items():
                stamps = (stamp for page_stamps in item['positions'].values()
                          for stamp in (page_stamps if isinstance(page_stamps, list) else [page_stamps]))
                if any(stamp.get('profile', '橫簽') == self.profile_choice.get()
                       for stamp in stamps) or field in ('export_dpi', 'output_dir'):
                    if any(item['positions'].values()):
                        item['saved'] = False
                        if not self.dragging:
                            self._schedule_autosave(path)
        self.render()

    def _on_autosave_setting(self):
        if not self.autosave_enabled.get():
            if self._autosave_timer is not None:
                self.root.after_cancel(self._autosave_timer)
                self._autosave_timer = None
            self._autosave_pending.clear()
        self.save_settings()

    def _schedule_autosave(self, path, delay=1100):
        """Debounce edits: export only after mouse-release or input settles."""
        if not self.autosave_enabled.get():
            return
        if path not in self.files or not any(self.files[path]['positions'].values()):
            return
        from signoff_v2 import has_v2_evidence
        from adobe_signature import count_adobe_signatures
        from parallel_merge import is_parallel
        if has_v2_evidence(path) or count_adobe_signatures(path) or is_parallel(path):
            # A signed input requires explicit confirm/append, not a rasterized
            # background draft that would lose the original evidence chain.
            if path == self.active:
                self.status.config(text='已簽署文件：新增簽名需按「階段簽署留證」才能儲存')
            return
        self._autosave_pending.add(path)
        if self._autosave_timer is not None:
            try: self.root.after_cancel(self._autosave_timer)
            except tk.TclError: pass
        self._autosave_timer = self.root.after(delay, self._flush_autosave)

    def _flush_autosave(self, paths=None):
        """Auto-export signed PDFs; errors remain visible and retryable."""
        if not self.autosave_enabled.get():
            self._autosave_pending.clear()
            return
        if self.dragging:
            if self._autosave_timer is not None:
                try: self.root.after_cancel(self._autosave_timer)
                except tk.TclError: pass
            self._autosave_timer = self.root.after(600, self._flush_autosave)
            return
        if self._autosave_timer is not None:
            try: self.root.after_cancel(self._autosave_timer)
            except tk.TclError: pass
            self._autosave_timer = None
        requested = set(paths) if paths is not None else set(self._autosave_pending)
        self._autosave_pending.difference_update(requested)
        for path in requested:
            if path not in self.files or not any(self.files[path]['positions'].values()):
                continue
            try:
                error = self.save_one(path)
                if error:
                    self.status.config(text=f'自動儲存未完成：{error}')
                elif path == self.active:
                    self.status.config(text=f'已自動儲存：{os.path.basename(self.last_saved[path])}')
            except Exception as exc:
                logging.exception('Auto-save failed for %s', path)
                self.status.config(text=f'自動儲存失敗：{exc}（可按儲存重試）')
        # A tab-close flush must not cancel other documents' pending saves.
        if self._autosave_pending and self._autosave_timer is None:
            self._autosave_timer = self.root.after(1100, self._flush_autosave)

    def _sync_date_vars_from_stamp(self, stamp):
        if 'date_offset_x' not in stamp or 'date_offset_y' not in stamp:
            return
        geom = self._date_geometry(stamp)
        if not geom:
            return
        dx_pt, dy_pt, tw, th, *_ = geom
        sw, sh = self._stamp_dims(stamp)
        ratio = self._stamp_scale(stamp)
        spec = self._stamp_profile(stamp)
        kind = spec.get('stamp_kind', 'image')
        base_x, base_y = 0.0, 0.0
        if kind == 'round_date':
            base_x, base_y = (sw - tw) / 2, sh * 0.51 - th / 2
        elif kind in ('text', 'hybrid', 'rect', 'round', 'check', 'cross'):
            base_y = sh + 2 * ratio
        new_dx = round(max(-300.0, min(300.0, (dx_pt - base_x) / ratio)), 1)
        new_dy = round(max(-300.0, min(300.0, (dy_pt - base_y) / ratio)), 1)
        stamp['date_dx'] = new_dx
        stamp['date_dy'] = new_dy
        stamp.pop('date_offset_x', None)
        stamp.pop('date_offset_y', None)
        profile_name = stamp.get('profile', '橫簽')
        if profile_name in self.profiles:
            prof = self.profiles[profile_name]
            prof['date_dx'] = new_dx
            prof['date_dy'] = new_dy
            kinds = prof.setdefault('kind_settings', self._default_kind_settings(prof))
            kinds.setdefault(kind, self._default_kind_settings(prof)[kind])
            kinds[kind]['date_dx'] = new_dx
            kinds[kind]['date_dy'] = new_dy
            if profile_name == self.profile_choice.get():
                self._applying_profile = True
                try:
                    self.date_dx.set(new_dx)
                    self.date_dy.set(new_dy)
                finally:
                    self._applying_profile = False
            self.save_settings()

    def on_release(self, event=None):
        was_dragging = self.dragging
        self.dragging = None
        if was_dragging == 'date' and self.active in self.files:
            item = self.files[self.active]
            index = self._selected_index(item, item['page'])
            if index is not None:
                self._sync_date_vars_from_stamp(self._stamps(item, item['page'])[index])
        if was_dragging == 'resize' and self._resize_changed and self.active in self.files:
            item = self.files[self.active]
            index = self._selected_index(item, item['page'])
            if index is not None:
                stamp = self._stamps(item, item['page'])[index]
                profile = stamp.get('profile', '橫簽')
                width = self._stamp_width_mm(stamp)
                if profile in self.profiles:
                    self.profiles[profile]['width_mm'] = width
                    if profile == self.profile_choice.get():
                        self._applying_profile = True
                        try:
                            self.width_mm.set(width)
                        finally:
                            self._applying_profile = False
                    self.save_settings()
            self._resize_changed = False
        if was_dragging and self.active in self.files:
            item = self.files[self.active]
            if not item['saved']:
                self._schedule_autosave(self.active)

    def save_settings(self):
        if self._save_timer is not None:
            try: self.root.after_cancel(self._save_timer)
            except tk.TclError: pass
        self._save_timer = None
        try:
            d = self.settings()
            os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
            tmp = self.config_path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as fp: json.dump(d, fp, ensure_ascii=False, indent=2)
            os.replace(tmp, self.config_path)
        except (OSError, ValueError, tk.TclError): pass

    def restore_signature(self):
        self.signature = self._stamp_image({'profile': self.profile_choice.get()})
        if hasattr(self, 'signature_picker'):
            label = self.profile_choice.get()
            self.signature_picker.configure(text=('✓ 圖片已設定' if self._profile_image(self.profile_choice.get()) is not None
                                                  else '📂 選擇簽名 PNG'))

    def change_zoom(self, multiplier):
        if not self.active: return
        x, y, w, h, old_scale = self.geom()
        self.zoom = max(0.25, min(5, old_scale * multiplier))
        self.fit = False
        self.render()
        self.save_settings()

    def zoom_100(self):
        self.fit = False; self.zoom = 1.0; self.render(); self.save_settings()


    def toggle_split_compare(self):
        """Toggle 50/50 side-by-side PDF comparison overlay with optional sync scroll."""
        if getattr(self, '_split_compare_frame', None) is not None and self._split_compare_frame.winfo_exists():
            self._close_split_compare()
            return
        if self._pdf_editor is not None:
            messagebox.showwarning('左右比較', '請先套用或關閉目前的 PDF 編輯。', parent=self.root)
            return
        if not self.files:
            messagebox.showinfo('左右比較', '請先開啟至少一份 PDF 文件。', parent=self.root)
            return
        self._open_split_compare()

    def _close_split_compare(self):
        frame = getattr(self, '_split_compare_frame', None)
        if frame is not None and frame.winfo_exists():
            frame.place_forget()
            frame.destroy()
        self._split_compare_frame = None
        if getattr(self, '_split_compare_button', None) is not None:
            try:
                self._split_compare_button.state(['!selected'])
            except tk.TclError:
                pass
        self.status.config(text='已關閉左右並排比較。')

    def _open_split_compare(self):
        palette = THEME_PALETTES.get(self.theme_choice.get(), THEME_PALETTES['清爽藍'])
        viewer = self._plugin_viewer
        frame = tk.Frame(viewer, bg=palette['canvas'])
        self._split_compare_frame = frame
        frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        frame.lift()
        if getattr(self, '_split_compare_button', None) is not None:
            try:
                self._split_compare_button.state(['selected'])
            except tk.TclError:
                pass

        # Top control bar for split comparison
        ctrl = tk.Frame(frame, bg=palette['toolbar'], pady=4)
        ctrl.pack(fill='x')
        paths = list(self.files)
        labels = [f"{i+1}. {self.files[p].get('display_name') or os.path.basename(p)}" for i, p in enumerate(paths)]
        path_map = dict(zip(labels, paths))
        left_idx = paths.index(self.active) if self.active in paths else 0
        right_idx = (left_idx + 1) % len(paths) if len(paths) > 1 else left_idx

        left_var = tk.StringVar(value=labels[left_idx])
        right_var = tk.StringVar(value=labels[right_idx])
        sync_var = tk.BooleanVar(value=True)
        state = {
            'left_page': self.files[paths[left_idx]]['page'],
            'right_page': self.files[paths[right_idx]]['page'],
            'syncing': False,
            'photos': [None, None],
        }

        tk.Label(ctrl, text='左側：', bg=palette['toolbar'], fg=palette['text'],
                 font=('Microsoft JhengHei UI', 9, 'bold')).pack(side='left', padx=(8, 2))
        left_combo = ttk.Combobox(ctrl, textvariable=left_var, values=labels, state='readonly', width=22)
        left_combo.pack(side='left', padx=2)
        left_page_lbl = tk.Label(ctrl, text='', bg=palette['toolbar'], fg=palette['subtle'], font=('Consolas', 9))
        left_page_lbl.pack(side='left', padx=(2, 8))

        tk.Label(ctrl, text='右側：', bg=palette['toolbar'], fg=palette['text'],
                 font=('Microsoft JhengHei UI', 9, 'bold')).pack(side='left', padx=(8, 2))
        right_combo = ttk.Combobox(ctrl, textvariable=right_var, values=labels, state='readonly', width=22)
        right_combo.pack(side='left', padx=2)
        right_page_lbl = tk.Label(ctrl, text='', bg=palette['toolbar'], fg=palette['subtle'], font=('Consolas', 9))
        right_page_lbl.pack(side='left', padx=(2, 8))

        ttk.Checkbutton(ctrl, text='文件同步捲動', variable=sync_var).pack(side='left', padx=10)
        ttk.Button(ctrl, text='上一頁', width=6, command=lambda: step_page(-1)).pack(side='left', padx=2)
        ttk.Button(ctrl, text='下一頁', width=6, command=lambda: step_page(1)).pack(side='left', padx=2)
        ttk.Button(ctrl, text='關閉比較', command=self._close_split_compare).pack(side='right', padx=8)

        # 50/50 evenly split body
        body = tk.Frame(frame, bg=palette['canvas'])
        body.pack(fill='both', expand=True)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1, uniform='split_cmp')
        body.grid_columnconfigure(1, weight=1, uniform='split_cmp')

        def make_pane(col):
            pane = tk.Frame(body, bg=palette['canvas'], highlightthickness=1, highlightbackground=palette['edge'])
            pane.grid(row=0, column=col, sticky='nsew', padx=(4, 2) if col == 0 else (2, 4), pady=4)
            pane.grid_rowconfigure(0, weight=1)
            pane.grid_columnconfigure(0, weight=1)
            c = tk.Canvas(pane, bg=palette['canvas'], highlightthickness=0, xscrollincrement=10, yscrollincrement=10)
            vs = ttk.Scrollbar(pane, orient='vertical', style='PDFQuickSign.Dark.Vertical.TScrollbar')
            hs = ttk.Scrollbar(pane, orient='horizontal', style='PDFQuickSign.Dark.Horizontal.TScrollbar')
            c.grid(row=0, column=0, sticky='nsew')
            vs.grid(row=0, column=1, sticky='ns')
            hs.grid(row=1, column=0, sticky='ew')
            return c, vs, hs

        c_left, vs_left, hs_left = make_pane(0)
        c_right, vs_right, hs_right = make_pane(1)

        def sync_yview(src, dst, *args):
            src.yview(*args)
            if sync_var.get() and not state['syncing']:
                state['syncing'] = True
                try:
                    dst.yview_moveto(src.yview()[0])
                finally:
                    state['syncing'] = False

        def sync_xview(src, dst, *args):
            src.xview(*args)
            if sync_var.get() and not state['syncing']:
                state['syncing'] = True
                try:
                    dst.xview_moveto(src.xview()[0])
                finally:
                    state['syncing'] = False

        vs_left.configure(command=lambda *a: sync_yview(c_left, c_right, *a))
        vs_right.configure(command=lambda *a: sync_yview(c_right, c_left, *a))
        hs_left.configure(command=lambda *a: sync_xview(c_left, c_right, *a))
        hs_right.configure(command=lambda *a: sync_xview(c_right, c_left, *a))
        c_left.configure(yscrollcommand=vs_left.set, xscrollcommand=hs_left.set)
        c_right.configure(yscrollcommand=vs_right.set, xscrollcommand=hs_right.set)

        def on_wheel(src, dst, event):
            step = -2 if event.delta > 0 else 2
            src.yview_scroll(step, 'units')
            if sync_var.get() and not state['syncing']:
                state['syncing'] = True
                try:
                    dst.yview_moveto(src.yview()[0])
                finally:
                    state['syncing'] = False
            return 'break'

        c_left.bind('<MouseWheel>', lambda e: on_wheel(c_left, c_right, e))
        c_right.bind('<MouseWheel>', lambda e: on_wheel(c_right, c_left, e))

        def render_side(side):
            if not frame.winfo_exists():
                return
            canvas = c_left if side == 0 else c_right
            p = path_map.get(left_var.get() if side == 0 else right_var.get())
            if p not in self.files:
                return
            item = self.files[p]
            key = 'left_page' if side == 0 else 'right_page'
            page_idx = max(0, min(state[key], len(item['doc']) - 1))
            state[key] = page_idx
            page = item['doc'][page_idx]
            cw = max(160, canvas.winfo_width() - 16)
            scale = max(0.3, min(cw / max(1.0, page.rect.width), 2.0))
            stamps = self._stamps(item, page_idx)
            img = self.compose_page_image(item['doc'], page_idx, stamps, scale, validate=False)
            photo = ImageTk.PhotoImage(img, master=self.root)
            state['photos'][side] = photo
            canvas.delete('all')
            x = max(8, (cw - img.width) // 2)
            canvas.create_image(x, 8, image=photo, anchor='nw')
            canvas.configure(scrollregion=(0, 0, max(x + img.width + 8, cw), img.height + 16))
            lbl = left_page_lbl if side == 0 else right_page_lbl
            lbl.configure(text=f'第 {page_idx+1}/{len(item["doc"])} 頁')

        def render_both(_e=None):
            render_side(0)
            render_side(1)

        def step_page(delta):
            state['left_page'] += delta
            if sync_var.get():
                state['right_page'] += delta
            render_both()

        left_combo.bind('<<ComboboxSelected>>', lambda _e: render_side(0))
        right_combo.bind('<<ComboboxSelected>>', lambda _e: render_side(1))
        c_left.bind('<Configure>', lambda _e: render_side(0))
        c_right.bind('<Configure>', lambda _e: render_side(1))
        self.root.after_idle(render_both)
        self.status.config(text='已開啟左右均分比較預覽；勾選「文件同步捲動」可同步捲動與翻頁。')

    def zoom_fit(self):
        self.fit = True; self.render(); self.save_settings()

    def on_zoom_wheel(self, event):
        self.change_zoom(1.2 if event.delta > 0 else 1 / 1.2)
        return 'break'

    def on_scroll_wheel(self, event):
        self.canvas.yview_scroll(-1 if event.delta > 0 else 1, 'units')
        return 'break'

    def register_pdf_drop_targets(self):
        # Outlook classic uses paired virtual file formats, Explorer uses CF_HDROP.
        # Register only the actual document surfaces. Registering every child
        # widget (previously ~178) delayed startup and added no useful targets.
        formats = (DND_FILES, FileGroupDescriptorW, FileGroupDescriptor, DND_ALL)
        registered = 0

        targets = (self.root, self.tabs, self.canvas, self._office_panel)
        for widget in dict.fromkeys(targets):
            try:
                widget.drop_target_register(*formats)
                widget.dnd_bind('<<DropEnter>>', self.on_drop_enter)
                widget.dnd_bind('<<DropPosition>>', self.on_drop_enter)
                widget.dnd_bind('<<Drop>>', self.on_drop)
                registered += 1
            except Exception:
                logging.exception('DnD target registration failed: %s', widget)
        logging.info('Drag-and-drop registered %d widgets', registered)
        return registered > 0

    def on_drop_enter(self, event):
        return COPY

    def cache_virtual_attachment(self, path):
        # 同名附件每次都產生獨立的安全名稱；資料僅留在此程式生命週期內。
        folder = self.attachment_cache.name
        name = os.path.basename(path)
        stem, ext = os.path.splitext(name)
        target = os.path.join(folder, name)
        suffix = 2
        while os.path.exists(target):
            target = os.path.join(folder, f'{stem}_{suffix}{ext}')
            suffix += 1
        shutil.copy2(path, target)
        return target

    def _open_mail_session(self, mail, entry_id, store_id):
        """Load attachments from one message and bind only those tabs for reply."""
        from outlook_bridge import save_mail_documents
        documents = save_mail_documents(mail, self.attachment_cache.name)
        if not documents:
            messagebox.showinfo('沒有可簽署附件', '目前郵件沒有可簽署的 PDF 或 Office 附件。')
            return False
        paths = [path for path in documents if self.open_document(path)]
        if not paths:
            raise RuntimeError('文件附件匯入失敗')
        self.outlook_session = (entry_id, store_id, paths)
        self.reply_draft_opened = False
        self.reply_menu.entryconfigure(self._reply_menu_index, state='normal')
        self.reply_menu.entryconfigure(self._reply_all_menu_index, state='normal')
        self.reply_menu.entryconfigure(self._reply_cancel_menu_index, state='normal')
        self.status.config(text=f'已載入郵件的 {len(paths)} 份文件；可回覆簽署版本，或取消簽署退回原件')
        return True

    def open_outlook_job(self, job_file):
        """Called from exactly one Outlook toolbar command, not guessed selection."""
        try:
            from outlook_bridge import read_outlook_job, get_mail
            entry_id, store_id = read_outlook_job(job_file)
            mail = get_mail(entry_id, store_id)
            self._open_mail_session(mail, entry_id, store_id)
        except Exception as exc:
            logging.exception('Outlook button open failed')
            messagebox.showerror('Outlook 郵件匯入失敗', str(exc), parent=self.root)

    def import_from_outlook(self):
        """Existing one-click Classic Outlook import now also supports reply drafts."""
        if os.name != 'nt':
            messagebox.showwarning('Windows 限定', '此功能只支援 Windows 傳統版 Outlook。')
            return
        try:
            from outlook_import import get_selected_mail
            mail = get_selected_mail()
            self._open_mail_session(mail, str(mail.EntryID), str(mail.Parent.StoreID))
        except Exception as exc:
            logging.exception('Outlook import failed')
            messagebox.showerror('無法匯入 Outlook 附件',
                '請先在傳統 Outlook 選取一封郵件；新版 Outlook 不支援這種本機連接方式。'
                f'\n\n錯誤：{exc}')

    def _signoff_revision(self, path):
        """Snapshot of visible pending stamps and source bytes for Outlook safety."""
        import hashlib
        from audit_evidence import _canonical_json, _sha256_file
        item = self.files[path]
        changes = []
        for page in sorted(item['positions']):
            for stamp in self._stamps(item, page):
                img = self._stamp_image(stamp)
                changes.append({'page': page, 'placement': stamp,
                                'image_sha256': hashlib.sha256(img.tobytes()).hexdigest() if img else None,
                                'date': self._stamp_date_text(stamp),
                                'date_profile': self._stamp_profile(stamp)})
        return hashlib.sha256(_canonical_json({'source_sha256':_sha256_file(path),
                                                'changes':changes})).hexdigest()

    def reply_without_signing(self, reply_all=False):
        """Return the unmodified mail PDFs when signing is cancelled or deferred.

        This action does not require a signature profile, CA certificate, or
        successful earlier signoff. It never sends the message automatically.
        """
        session = self.outlook_session
        if not session:
            messagebox.showwarning('沒有來源郵件', '請先從 Outlook 匯入原始郵件。', parent=self.root)
            return
        if self.reply_draft_opened:
            messagebox.showinfo('回覆草稿已開啟', '請使用現有 Outlook 草稿。', parent=self.root)
            return
        entry_id, store_id, sources = session
        originals = [p for p in sources if os.path.isfile(p)]
        if not originals:
            messagebox.showerror('原件不存在', '找不到郵件匯入的原始文件，無法安全退回。', parent=self.root)
            return
        if not messagebox.askyesno('退回未簽署原件',
                f'將附上 {len(originals)} 份原始文件（不含目前編輯的簽署或日期），'
                '開啟 Outlook 回覆草稿。\n不執行數位簽章，也不自動寄出。\n\n確認退回？',
                parent=self.root):
            return
        try:
            from outlook_bridge import create_reply_draft
            draft = create_reply_draft(entry_id, store_id, originals, reply_all=reply_all)
            # Keep the original quoted message and allow the user to amend why
            # signing was cancelled. Even if body editing fails the draft exists.
            try:
                draft.Body = ('本次未完成簽署，原始文件附件退回供確認。\r\n\r\n'
                              + str(draft.Body or ''))
                draft.Save()
            except Exception:
                logging.exception('Outlook return-draft body editing failed')
                messagebox.showwarning('請補充退回原因',
                    '回覆草稿已開啟，但無法自動加入退回說明，請自行補充後再寄出。', parent=self.root)
            self.reply_draft_opened = True
            self.status.config(text='已開啟 Outlook 退回草稿（未簽署原件）；請檢查並自行傳送。')
        except Exception as exc:
            logging.exception('Create unsigned Outlook return draft failed')
            messagebox.showerror('無法建立 Outlook 退回草稿',
                f'沒有自動寄出郵件。請確認傳統 Outlook 仍開啟。\n\n{exc}', parent=self.root)

    def save_and_reply(self, reply_all=False):
        """Reply with verified signoff OR an explicitly approved unsealed draft.

        Cancellation/failure of a CA operation must not block the unsealed
        visible-stamp route; original-mail return has its own explicit command.
        """
        session = self.outlook_session
        if not session:
            messagebox.showwarning('沒有來源郵件', '請由 Outlook 按鈕開啟，或先匯入 Outlook 郵件。', parent=self.root)
            return
        if self.reply_draft_opened:
            messagebox.showinfo('回覆草稿已開啟', '請在 Outlook 既有草稿中檢查附件並自行按傳送。', parent=self.root)
            return
        entry_id, store_id, sources = session
        outputs, unsigned, unsealed = [], [], []
        try:
            from signoff_v2 import has_v2_evidence, verify_evidence_pdf
            for source in sources:
                if os.path.splitext(source)[1].lower() in self.OFFICE_EXTENSIONS:
                    signed_office = self.office_signed_outputs.get(source)
                    if signed_office and os.path.isfile(signed_office):
                        outputs.append(signed_office)
                    elif self._document_signature_status(source) == 'signed':
                        outputs.append(source)
                    else:
                        unsigned.append(os.path.basename(source))
                    continue
                if source not in self.files:
                    continue
                item = self.files[source]
                confirmed = self.confirmed_outputs.get(source)
                if (confirmed and os.path.isfile(confirmed[0])
                        and confirmed[1] == self._signoff_revision(source)):
                    verified_file = confirmed[0]
                    # Both intermediate PDFQuickSign evidence and final Adobe
                    # /Sig can be returned, but only after their own validation.
                    verified_any = False
                    if has_v2_evidence(verified_file):
                        if not verify_evidence_pdf(verified_file)['valid']:
                            raise RuntimeError('階段簽署 PDF 驗證未通過，不附加至 Outlook 回覆')
                        verified_any = True
                    from adobe_signature import count_adobe_signatures, inspect_adobe_signature
                    if count_adobe_signatures(verified_file):
                        if not inspect_adobe_signature(verified_file)['valid']:
                            raise RuntimeError('Adobe 數位簽章驗證未通過，不附加至 Outlook 回覆')
                        verified_any = True
                    if not verified_any:
                        raise RuntimeError('回覆檔案找不到可驗證簽署證據，拒絕將草稿誤認為已正式簽署')
                    outputs.append(verified_file)
                    continue
                if not any(item['positions'].values()):
                    unsigned.append(os.path.basename(source))
                    continue
                if has_v2_evidence(source):
                    raise RuntimeError('已有正式簽署證據的來源 PDF 不可用一般儲存重建；請先完成追加階段簽署')
                prior_output = self.last_saved.get(source)
                if not item['saved'] or not prior_output or not os.path.isfile(prior_output):
                    error = self.save_one(source)
                    if error:
                        raise RuntimeError(f'{os.path.basename(source)}：{error}')
                output = self.last_saved[source]
                if not os.path.isfile(output):
                    raise RuntimeError(f'{os.path.basename(source)}：找不到已儲存的簽名草稿')
                outputs.append(output)
                unsealed.append(os.path.basename(source))
            if not outputs:
                messagebox.showwarning('尚未完成簽名',
                    '沒有可回覆的已簽署文件；若要取消簽署，請使用「Outlook：取消簽署／退回原件」。',
                    parent=self.root)
                return
            prompts = []
            if unsealed:
                prompts.append('以下 PDF 只有可見簽名／日期，沒有完成 CA 數位簽章：\n'
                               + '\n'.join(unsealed[:8]))
            if unsigned:
                prompts.append('以下文件尚未簽署，不會加入回覆：\n'
                               + '\n'.join(unsigned[:8]))
            if prompts and not messagebox.askyesno('確認回覆附件',
                    '\n\n'.join(prompts)
                    + '\n\n確認仍要附上目前版本並開啟 Outlook 草稿？（不自動寄出）',
                    parent=self.root):
                return
            from outlook_bridge import create_reply_draft
            create_reply_draft(entry_id, store_id, outputs, reply_all=reply_all)
            self.reply_draft_opened = True
            self.status.config(text=f'已開啟 Outlook {"全部回覆" if reply_all else "回覆"}草稿，'
                                f'附件 {len(outputs)} 份（未封存 {len(unsealed)} 份）；請自行傳送。')
        except Exception as exc:
            logging.exception('Create Outlook reply draft failed')
            messagebox.showerror('建立 Outlook 回覆草稿失敗',
                f'沒有自動寄出郵件；可使用「取消簽署／退回原件」回覆。\n\n{exc}', parent=self.root)

    OFFICE_EXTENSIONS = frozenset({'.docx', '.xlsx', '.pptx'})

    def pick_files(self):
        paths = filedialog.askopenfilenames(parent=self.root,
            filetypes=[('PDF / Office 文件', '*.pdf *.docx *.xlsx *.pptx'),
                       ('PDF 文件', '*.pdf'),
                       ('Word 文件', '*.docx'), ('Excel 文件', '*.xlsx'),
                       ('PowerPoint 文件', '*.pptx')])
        for path in paths:
            self.open_document(path)

    def open_document(self, path):
        if self._pdf_editor is not None:
            self.status.config(text='請先完成目前的 PDF 編輯，再開啟其他文件。')
            return False
        extension = os.path.splitext(str(path))[1].lower()
        if extension == '.pdf':
            return self.add_file(path)
        if extension in self.OFFICE_EXTENSIONS:
            return self.add_office_file(path)
        messagebox.showwarning('不支援的文件',
            '目前可直接簽署 PDF、DOCX、XLSX、PPTX；舊 DOC/XLS/PPT 請先轉換。',
            parent=self.root)
        return False

    def _document_signature_status(self, path):
        """Lightweight tab badge; validation remains in the signing tools."""
        try:
            extension=os.path.splitext(path)[1].lower()
            if extension=='.pdf':
                from adobe_signature import count_adobe_signatures
                from signoff_v2 import has_v2_evidence
                from parallel_merge import is_parallel
                return ('signed' if (count_adobe_signatures(path) or
                        has_v2_evidence(path) or is_parallel(path)) else 'unsigned')
            if extension in self.OFFICE_EXTENSIONS:
                from office_native import inspect_office_package
                return 'signed' if inspect_office_package(path) else 'unsigned'
        except Exception:
            logging.exception('Could not inspect document signature badge: %s',path)
            return 'unknown'
        return 'unknown'

    @staticmethod
    def _tab_caption(path,status):
        # Compact state glyphs keep tabs scannable without repeating words.
        glyph={'signed':'✓','unsigned':'○','edited':'✎','unknown':'?'}.get(status,'?')
        return f'{glyph}  {os.path.basename(path)[:24]}'

    def add_office_file(self, path):
        if self._pdf_editor is not None:
            self.status.config(text='請先完成目前的 PDF 編輯，再開啟 Office 文件。')
            return False
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            messagebox.showerror('Office 文件不存在', path, parent=self.root)
            return False
        if path not in self.office_files:
            tab = ttk.Frame(self.tabs)
            signature_status=self._document_signature_status(path)
            self.office_files[path] = {'tab': tab,'signature_status':signature_status}
            self.tabs.add(tab,text=self._tab_caption(path,signature_status))
        self.tabs.select(self.office_files[path]['tab'])
        self._active_office_path = path
        self.active = None
        self._set_window_mode('Office 預覽／編輯')
        self._show_office_panel(path)
        self.status.config(text='Office 文件已開啟；上方「數位簽章」將建立原生簽章副本。')
        return True

    def _close_office_viewer_plugin(self):
        state = getattr(self, '_office_plugin_state', None)
        self._office_plugin_state = None
        if state is None:
            return
        try:
            close_fn = getattr(state['instance'], 'close', None)
            if callable(close_fn):
                close_fn()
        except Exception:
            pass
        try:
            state['service'].close()
        except Exception:
            pass
        frame = state.get('frame')
        if frame is not None and frame.winfo_exists():
            frame.destroy()

    def _ensure_office_viewer_plugin(self):
        if not self.plugins_enabled:
            return None
        state = getattr(self, '_office_plugin_state', None)
        if state is not None and state['frame'].winfo_exists():
            return state
        from plugin_host import discover_plugins, load_plugin, missing_plugin_modules
        from plugin_services import PluginServices
        try:
            specs, _ = discover_plugins(self._plugin_root())
        except OSError:
            return None
        disabled = self._disabled_plugin_ids()
        if disabled is None:
            return None
        spec = next((s for s in specs if s.id == 'office-viewer'), None)
        if (spec is None or spec.id in disabled
                or spec.id in getattr(self, '_removed_plugin_ids', ())
                or missing_plugin_modules(spec)):
            return None
        palette = THEME_PALETTES.get(self.theme_choice.get(), THEME_PALETTES['清爽藍'])
        frame = tk.Frame(self._plugin_viewer, bg=palette['panel'])
        hdr = tk.Frame(frame, bg=palette['toolbar'], pady=3)
        hdr.pack(fill='x')
        hdr_label = tk.Label(hdr, text='  Office 預覽', bg=palette['toolbar'], fg=palette['text'],
                             font=('Microsoft JhengHei UI', 10, 'bold'))
        hdr_label.pack(side='left')
        ttk.Button(hdr, text='使用原生 Office 編輯', command=self.edit_active_office_file,
                   style='PDFQuickSign.Secondary.TButton').pack(side='right', padx=8)
        content_host = tk.Frame(frame, bg=palette['panel'])
        content_host.pack(fill='both', expand=True)
        service = PluginServices(self, spec.id)
        try:
            instance = load_plugin(spec, service, content_host)
        except Exception:
            logging.exception('Embedded OfficeViewer plugin failed to load')
            service.close()
            if frame.winfo_exists():
                frame.destroy()
            return None
        state = {'id': spec.id, 'spec': spec, 'frame': frame,
                 'header_label': hdr_label, 'instance': instance, 'service': service}
        self._office_plugin_state = state
        return state

    def _show_office_panel(self, path=None):
        state = getattr(self, '_office_plugin_state', None)
        if path:
            plugin_state = self._ensure_office_viewer_plugin()
            if plugin_state is not None:
                self._office_panel.place_forget()
                plugin_state['header_label'].configure(text=f'  Office 預覽｜{os.path.basename(path)}')
                plugin_state['frame'].place(relx=0, rely=0, relwidth=1, relheight=1)
                plugin_state['frame'].lift()
                open_fn = getattr(plugin_state['instance'], 'open_path', None)
                if callable(open_fn):
                    try:
                        open_fn(path)
                    except Exception:
                        logging.exception('OfficeViewer open_path failed for %s', path)
                return
            if state is not None and state['frame'].winfo_exists():
                state['frame'].place_forget()
            self._office_path_label.configure(text=path)
            self._office_panel.place(relx=0, rely=0, relwidth=1, relheight=1)
            self._office_panel.lift()
        else:
            self._office_panel.place_forget()
            if state is not None and state['frame'].winfo_exists():
                state['frame'].place_forget()

    def on_office_context(self, event):
        """Show host commands for the selected Office document panel."""
        selected = self.tabs.select()
        if not any(str(item['tab']) == selected for item in self.office_files.values()):
            return 'break'
        palette = THEME_PALETTES.get(self.theme_choice.get(), THEME_PALETTES['清爽藍'])
        style = {'background':palette['panel'], 'foreground':palette['text'],
                 'activebackground':palette['selected'], 'activeforeground':'#FFFFFF'}
        menu = tk.Menu(self._office_panel, tearoff=False, **style)
        menu.add_command(label='使用 Office 預覽／編輯', command=self.edit_active_office_file)
        menu.add_command(label='Office 數位簽章', command=self.sign_active_document)
        submenu = tk.Menu(menu, tearoff=False, **style)
        self._populate_plugin_commands(submenu, None, 'context')
        menu.add_separator()
        menu.add_cascade(label='外掛文件命令', menu=submenu)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
            menu.destroy()
        return 'break'

    def edit_active_office_file(self):
        path = self._active_office_path
        if not path:
            return
        if os.name != 'nt':
            messagebox.showerror('Office 無法開啟', '這項功能需要 Windows 與已安裝的 Office。', parent=self.root)
            return
        try:
            os.startfile(path)
            self.status.config(text='已透過 Office 開啟預覽／編輯；請儲存並關閉文件，再返回數位簽章。')
        except OSError as exc:
            messagebox.showerror('Office 無法開啟', str(exc), parent=self.root)

    def sign_active_document(self):
        '''One primary command dispatches by actual active file format.'''
        if self._pdf_editor is not None:
            messagebox.showwarning('編輯尚未完成',
                '請先按「套用編輯」載入編輯稿，再進行數位簽章。', parent=self.root)
            return
        if self._active_office_path:
            return self._sign_office_document(self._active_office_path)
        if self.active in self.files:
            return self.seal_for_adobe()
        path = filedialog.askopenfilename(parent=self.root,
            title='選擇要數位簽章的 PDF／Office 文件',
            filetypes=[('PDF / Office 文件', '*.pdf *.docx *.xlsx *.pptx')])
        if not path or not self.open_document(path):
            return
        if path.lower().endswith('.pdf'):
            return self.seal_for_adobe()
        return self._sign_office_document(os.path.abspath(path))

    def _sign_office_document(self, path):
        '''Native OOXML signature; Office itself chooses certificate and verifies.

        Never convert Office to PDF, overwrite its original, or claim that a
        visible typed-name stamp constitutes an Office digital signature.
        '''
        if not messagebox.askyesno('Office 原生數位簽章',
            f'文件：{os.path.basename(path)}\n\n'
            '請先在 Word／Excel／PowerPoint 儲存並關閉這份文件。\n'
            '將複製文件並由 Office 選擇符合文件簽署用途的憑證，\n'
            '簽署後再驗證，成功才另存新文件；原稿不變。\n\n要繼續嗎？',
            parent=self.root):
            return
        try:
            from office_native import sign_office_file
            self.status.config(text='正在進行 Office 原生簽章；請在 Office 選擇憑證。')
            self.root.update_idletasks()
            output = sign_office_file(path, self.output_dir.get() or os.path.dirname(path))
            signed_path = output['path']
            self.office_signed_outputs[path] = signed_path
            if not self.add_office_file(signed_path):
                raise RuntimeError('簽章已完成，但無法在工作區開啟已簽檔案。')
            self.status.config(text='Office 原生數位簽章已完成，已切換至已簽署的副本。')
            messagebox.showinfo('Office 數位簽章完成',
                f'已產生並經 Office 驗證：\n{signed_path}\n\n'
                '可透過 Office 的簽章檢視確認憑證信任鏈。', parent=self.root)
            return output
        except Exception as exc:
            logging.exception('Office native signing failed')
            messagebox.showerror('Office 數位簽章失敗', str(exc), parent=self.root)
            return None

    def on_drop(self, event):
        # FileGroupDescriptorW/FileContents：tkDnD 自動轉成暫存檔路徑，
        # 與檔案總管 CF_HDROP 一起在主視窗直接接收。
        try:
            paths = self.root.tk.splitlist(event.data)
        except Exception as exc:
            logging.exception('Drop data decode failed')
            messagebox.showerror('無法接收拖放資料', f'拖放資料讀取失敗：{exc}')
            return COPY
        kind = str(getattr(event, 'type', ''))
        is_virtual = 'FileGroupDescriptor' in kind
        logging.info('Drop received; type=%s, names=%d', kind, len(paths))
        loaded = 0
        failures = []
        for p in paths:
            p = str(p)
            if os.path.splitext(p)[1].lower() not in ({'.pdf'} | self.OFFICE_EXTENSIONS):
                continue
            if not os.path.isfile(p):
                failures.append(f'{os.path.basename(p)}：未收到可讀取的檔案內容')
                continue
            try:
                # 虛擬附件不依賴 Outlook 的暫存目錄存活時間。
                source = self.cache_virtual_attachment(p) if is_virtual else p
                if self.open_document(source):
                    loaded += 1
            except (OSError, ValueError) as exc:
                failures.append(f'{os.path.basename(p)}：{exc}')
        if failures:
            messagebox.showwarning('PDF 拖放未完全成功', '\n'.join(failures[:5]))
        elif not loaded:
            self.status.config(text='未收到可讀取的 PDF／Office 文件。傳統 Outlook 可改按「匯入 Outlook 郵件附件」。')
            logging.warning('Drop had no supported document; type=%s', kind)
        return COPY

    def add_file(self, path):
        if self._pdf_editor is not None:
            self.status.config(text='請先完成目前的 PDF 編輯，再開啟另一份 PDF。')
            return False
        path = os.path.abspath(path)
        if path in self.files:
            self.tabs.select(self.files[path]['tab']); return True
        try:
            doc = _pdf_engine().open(path)
            if doc.needs_pass: raise ValueError('PDF 已加密，請先解除密碼')
            if len(doc) == 0: raise ValueError('PDF 沒有頁面')
            tab = ttk.Frame(self.tabs)
            # Notebook pages are created after initial registration.
            if self.dnd_available:
                try:
                    tab.drop_target_register(DND_FILES, FileGroupDescriptorW, FileGroupDescriptor, DND_ALL)
                    tab.dnd_bind('<<DropEnter>>', self.on_drop_enter)
                    tab.dnd_bind('<<DropPosition>>', self.on_drop_enter)
                    tab.dnd_bind('<<Drop>>', self.on_drop)
                except Exception:
                    logging.exception('New document tab DnD registration failed')
            signature_status=self._document_signature_status(path)
            self.files[path] = {'doc': doc, 'page': 0, 'positions': {}, 'selected': {},
                                'tab': tab, 'saved': False, 'rotation_dirty': False,
                                'signature_status':signature_status,
                                'display_name':os.path.basename(path), 'origin_path':path}
            self.tabs.add(tab,text=self._tab_caption(path,signature_status))
            self.tabs.select(tab)
            self._active_office_path = None
            self._show_office_panel()
            self.active = path
            self.render()
            return True
        except Exception as exc:
            messagebox.showerror('無法開啟 PDF', f'{path}\n{exc}')
            return False

    def _editor_source_path(self):
        """Choose the current visible revision, never silently edit an old file."""
        if not self.active or self.active not in self.files:
            raise ValueError('請先使用「開啟」載入一份 PDF，再進入編輯模式。')
        current = self.active
        item = self.files[current]
        if item.get('rotation_dirty'):
            raise ValueError('目前頁面有尚未儲存的旋轉變更。請先處理旋轉後再編輯，避免編輯錯誤版本。')
        has_stamps = any(item['positions'].values())
        if has_stamps:
            if not item['saved']:
                if not messagebox.askyesno('編輯目前文件',
                        '目前有尚未儲存的圖片簽名／日期。\n'
                        '必須先存成可見簽名稿，才能進入 PDF 編輯。\n'
                        '這不會建立 CA 數位簽章。是否繼續？', parent=self.root):
                    return None
                problem = self.save_one(current)
                if problem:
                    raise ValueError('目前簽名尚未保存，為避免編輯錯誤版本，已停止：' + problem)
            saved = self.last_saved.get(current)
            if not saved or not os.path.isfile(saved):
                raise ValueError('找不到目前可見簽名的已存檔版本，已停止編輯。')
            current = saved
        from adobe_signature import count_adobe_signatures
        from signoff_v2 import has_v2_evidence
        from parallel_merge import is_parallel
        if count_adobe_signatures(current) or has_v2_evidence(current) or is_parallel(current):
            raise ValueError('已簽章的 PDF 不允許直接改寫。若需修改，請先從未簽署原稿建立新版本。')
        return current

    def _accept_pdf_edit(self, path):
        """Use the SAME tab for the unsigned edited working revision.

        The original input PDF stays unchanged on disk, even though its tab
        is updated to refer to the private edited copy.  This never attaches
        or modifies an existing cryptographic PDF signature.
        """
        path = os.path.abspath(path)
        original = self.active
        if (original not in self.files or path == original or path in self.files
                or self.tabs.select() != str(self.files[original]['tab'])):
            raise RuntimeError('編輯稿交接時文件分頁狀態不正確；原稿保持不變。')
        doc = _pdf_engine().open(path)
        if doc.needs_pass or len(doc) == 0:
            doc.close()
            raise ValueError('編輯稿無法開啟；原稿保持不變。')
        previous = self.files[original]
        page = getattr(self._pdf_editor, 'page_index', 0)
        tab = previous['tab']
        revision = {'doc':doc, 'page':min(int(page),len(doc)-1),
                    'positions':{}, 'selected':{}, 'tab':tab,
                    'saved':False, 'rotation_dirty':False,
                    'unsigned_edit_document':True,'signature_status':'edited',
                    'display_name':previous.get('display_name',os.path.basename(original)),
                    'origin_path':previous.get('origin_path',original)}
        try:
            self.tabs.tab(tab,text=self._tab_caption(revision['display_name'],'edited'))
        except Exception:
            doc.close()
            raise
        self.files[path] = revision
        del self.files[original]
        self.active = path
        if self._plugin_last_document == original:
            self._plugin_last_document = path
        self._autosave_pending.discard(original)
        self.last_saved.pop(original,None)
        self.confirmed_outputs.pop(original,None)
        previous['doc'].close()
        return True

    def _needs_signoff_warning(self, path):
        return bool(self.files.get(os.path.abspath(path), {}).get('unsigned_edit_document'))

    def _on_pdf_editor_exit(self):
        """Restore signing tools and bindings on the SAME document canvas."""
        self._pdf_editor = None
        self._update_plugin_toolbar_availability()
        self._editing_source_tab = None
        self._pdf_editor_toolbar_host.pack_forget()
        if not self._toolbar_command_row.winfo_manager():
            self._toolbar_command_row.pack(fill='x', pady=(1, 0))
        self._signing_toolbar_bar.pack_configure(fill='x', expand=False, padx=6, pady=2)
        self.root.after_idle(self._update_toolbar_overflow)
        if not self._signing_toolbar_bar.winfo_manager():
            self._signing_toolbar_bar.pack(fill='both',expand=True,padx=6,pady=2)
        requested_group = getattr(self, '_toolbar_group_after_editor', None)
        self._toolbar_group_after_editor = None
        self._toggle_toolbar_group(requested_group or
                                   getattr(self, '_toolbar_group_before_editor', '簽署'))
        self._set_window_mode('文件工作區')
        self.render()
        if self._editing_canvas_view is not None:
            self.canvas.xview_moveto(self._editing_canvas_view[0])
            self.canvas.yview_moveto(self._editing_canvas_view[1])
        self._editing_canvas_view = None
        if self.active in self.files and self._needs_signoff_warning(self.active):
            self.status.config(text='編輯稿已更新在原分頁，尚未數位簽章。請按「數位簽章」完成簽署。')

    def _on_editor_page_render(self, page, count, scale):
        """Synchronize existing navigation/status instead of a second page list."""
        if self.active in self.files:
            self.files[self.active]['page'] = min(page, len(self.files[self.active]['doc'])-1)
        self.page_number.set(str(page+1))
        self.page_total.set(f'/ {count}')
        self.zoom_label.config(text=f'{round(scale*100)}%')

    def _ocr_from_editor(self):
        editor = self._pdf_editor
        if editor is None: return False
        if editor.session.dirty or editor._inline is not None:
            if not messagebox.askyesno('套用編輯並執行 OCR',
                    '目前有未套用的編輯，先套用到工作稿後再進行 OCR？', parent=self.root):
                return False
            if not editor.save_for_signing(): return False
        else:
            editor._close_editor()
        return self.open_document_tool('ocr')

    def open_pdf_editor(self):
        """Use the shared document workspace; Office edit uses its native app."""
        if self._active_office_path:
            return self.edit_active_office_file()
        if self._pdf_editor is not None:
            return
        try:
            current = self._editor_source_path()
            if current is None:
                return
            item = self.files[self.active]
            page = item['doc'][item['page']]
            if not page.get_text('text').strip() and page.get_image_info():
                if messagebox.askyesno('圖片型 PDF',
                    '目前頁面沒有可選取的文字，可能是掃描圖片。\n要先使用 OCR 建立可搜尋文字層嗎？原始檔不會覆寫。',parent=self.root):
                    self.open_document_tool('ocr')
                return
            # Import on demand: normal signing stays light-weight.
            from pdf_editor_gui import PdfEditorWindow
            self.hide_settings()
            palette = dict(THEME_PALETTES.get(self.theme_choice.get(), THEME_PALETTES['清爽藍']))
            icon_surface, icon_hover, icon_fg = getattr(
                self, '_icon_surface_colors',
                (palette['panel'], palette['badge_bg'], palette['text']))
            palette.update(icon_surface=icon_surface, icon_hover=icon_hover, icon_fg=icon_fg)
            self._pdf_editor_toolbar_host.configure(
                bg=palette['panel'], bd=0, highlightthickness=1,
                highlightbackground=palette['edge'])
            self._toolbar_group_before_editor = self._active_toolbar_group or '簽署'
            self._active_toolbar_group = 'PDF 編輯'
            self._sync_toolbar_group_colors()
            self._toolbar_command_row.pack_forget()
            self._toolbar_tab_strip.update_idletasks()
            tab_h = max(26, self._toolbar_tab_strip.winfo_reqheight())
            self._toolbar_canvas.configure(height=tab_h)
            self._signing_toolbar_bar.pack_configure(fill='x', expand=False, padx=6, pady=(2, 0))
            self._pdf_editor_toolbar_host.pack(fill='x', padx=6, pady=(1, 2))
            self._set_window_mode('文件工作區')
            self._editing_source_tab = self.tabs.select()
            self._editing_canvas_view = (self.canvas.xview()[0], self.canvas.yview()[0])
            selected_page = self.files[self.active]['page']
            self._pdf_editor = PdfEditorWindow(
                self.root, current,
                on_saved=self._accept_pdf_edit,
                work_dir=self.editor_cache.name,
                embedded_toolbar_host=self._pdf_editor_toolbar_host,
                shared_canvas=self.canvas,
                on_shared_page=self._on_editor_page_render,
                on_exit=self._on_pdf_editor_exit,
                page_transfer_callback=self.open_page_transfer_from_editor,
                save_callback=self.save_current,
                ocr_callback=self._ocr_from_editor,
                plugin_context_callback=lambda menu:self._populate_plugin_commands(menu, None, 'context', editor_mode=True),
                initial_page=selected_page,
                initial_fit=self.fit,
                initial_scale=self.zoom,
                theme_palette=palette,
            )
            if self._editing_canvas_view is not None:
                self.canvas.xview_moveto(self._editing_canvas_view[0])
                self.canvas.yview_moveto(self._editing_canvas_view[1])
            self.status.config(text='已顯示 PDF 編輯工具列；按「套用編輯」更新目前文件，原始檔不覆蓋。')
            return self._pdf_editor
        except Exception as exc:
            self._on_pdf_editor_exit()
            if isinstance(exc, ValueError):
                logging.info('PDF editor rejected the document: %s', exc)
                messagebox.showwarning('PDF 編輯無法開啟', str(exc), parent=self.root)
            else:
                logging.exception('PDF editor failed to open')
                messagebox.showerror('PDF 編輯無法開啟', str(exc), parent=self.root)

    def pick_signature(self):
        p = filedialog.askopenfilename(filetypes=[('PNG 圖片', '*.png')])
        if p:
            try:
                with Image.open(p) as img:
                    img.verify()
                # Built-in quick profiles adapt to the uploaded image.
                # An already vertical PNG must not be rotated again.
                with Image.open(p) as img:
                    is_vertical = img.height > img.width
                current = self.profile_choice.get()
                if current == '直簽':
                    self.profiles[current]['rotation'] = 0 if is_vertical else 90
                elif current == '橫簽':
                    self.profiles[current]['rotation'] = 270 if is_vertical else 0
                self.signature_path.set(os.path.abspath(p))
                self._update_rotation_combo()
                self.restore_signature()
                self._profile_edited()
                if self.signature is None:
                    raise ValueError('無法讀取簽名圖')
                self.render()
            except Exception as exc:
                messagebox.showerror('簽名圖片錯誤', str(exc))

    def pick_output(self):
        p = filedialog.askdirectory(initialdir=os.path.expanduser('~'))
        if p: self.output_dir.set(p)

    def _install_closable_tabs_style(self):
        """Draw a discrete clickable close element inside every notebook tab."""
        style = ttk.Style(self.root)
        # A ttk element belongs to the Tcl interpreter, not one QuickSign
        # instance. Reuse it when tests or an embedded host constructs another
        # app on the same root, and keep its image alive on that root.
        close_image = getattr(self.root, '_pdfqs_tab_close_image', None)
        if close_image is None:
            scale = max(1.0, float(self.root.tk.call('tk', 'scaling')) / 1.33)
            side = max(14, round(17 * scale))
            glyph = Image.new('RGBA', (side, side), (0, 0, 0, 0))
            draw = ImageDraw.Draw(glyph)
            inset = max(3, side // 4)
            draw.line((inset, inset, side - inset, side - inset),
                      fill=(239, 247, 255, 255), width=max(2, side // 8))
            draw.line((side - inset, inset, inset, side - inset),
                      fill=(239, 247, 255, 255), width=max(2, side // 8))
            close_image = ImageTk.PhotoImage(glyph, master=self.root)
            self.root._pdfqs_tab_close_image = close_image
        self._tab_close_image = close_image
        if 'PDFQuickSign.close' not in style.element_names():
            style.element_create('PDFQuickSign.close', 'image', close_image,
                                 border=0, sticky='')
        style.layout('PDFQuickSign.TNotebook.Tab', [
            ('Notebook.tab', {'sticky': 'nswe', 'children': [
                ('Notebook.padding', {'side': 'top', 'sticky': 'nswe', 'children': [
                    ('Notebook.focus', {'side': 'left', 'sticky': 'nswe', 'children': [
                        ('Notebook.label', {'side': 'left', 'sticky': ''})
                    ]}),
                    ('PDFQuickSign.close', {'side': 'left', 'sticky': ''})
                ]})
            ]})
        ])

    def on_tab(self, event=None):
        selected = self.tabs.select()
        self.root.after_idle(self._update_plugin_toolbar_availability)
        if (self._pdf_editor is not None and not self._accepting_editor_handoff
                and selected != self._editing_source_tab):
            destination = selected
            self.tabs.select(self._editing_source_tab)
            editor = self._pdf_editor
            if editor.session.dirty or editor._inline is not None:
                choice = messagebox.askyesnocancel('切換文件',
                    '目前有未套用的編輯。\n選「是」套用編輯後切換；選「否」放棄編輯；選「取消」留在目前文件。', parent=self.root)
                if choice is None:
                    return
                if choice:
                    if not editor.save_for_signing(): return
                else:
                    editor._cancel_inline()
                    editor._close_editor()
            else:
                editor._close_editor()
            if destination in self.tabs.tabs():
                self.root.after_idle(lambda:self.tabs.select(destination))
            return
        self._sync_context_toolbar()
        self._hide_ribbon_plugin_workspaces()
        for state in self._plugin_tabs.values():
            state['frame'].place_forget()
        if self._ocr_progress_tab is not None:
            self._ocr_progress_panel.place_forget()
            if selected == self._ocr_progress_tab:
                self._show_document_tool();self._show_office_panel()
                self._ocr_progress_panel.place(relx=0,rely=0,relwidth=1,relheight=1)
                self._ocr_progress_panel.lift()
                self._set_window_mode('OCR 處理中')
                return
        if self._translation_progress_tab is not None:
            self._translation_progress_panel.place_forget()
            if selected == self._translation_progress_tab:
                self._show_document_tool()
                self._show_office_panel()
                self._translation_progress_panel.place(relx=0, rely=0, relwidth=1, relheight=1)
                self._translation_progress_panel.lift()
                self._set_window_mode('翻譯處理中')
                return
        if selected in self._plugin_tabs:
            self._show_document_tool()
            self._show_office_panel()
            state = self._plugin_tabs[selected]
            state['frame'].place(relx=0, rely=0, relwidth=1, relheight=1)
            state['frame'].lift()
            self._set_window_mode('外掛')
            try:
                focus = getattr(state['instance'], 'on_focus', None)
                if callable(focus): focus()
            except Exception:
                logging.exception('Plugin focus failed: %s', state['id'])
                self.status.config(text='外掛焦點處理失敗，請查看診斷紀錄。')
            return
        tool_mode = self._document_tool_tabs.get(selected)
        if tool_mode:
            self.active = None
            self._active_office_path = None
            self._show_document_tool(tool_mode)
            return
        self._show_document_tool()
        self.active = None
        self._active_office_path = None
        for p, item in self.files.items():
            if str(item['tab']) == selected:
                self.active = p
                self._plugin_last_document = p
                break
        if self.active is None:
            for p, item in self.office_files.items():
                if str(item['tab']) == selected:
                    self._active_office_path = p
                    self._plugin_last_document = p
                    break
        self._notify_plugin_document_changed()
        self._show_office_panel(self._active_office_path)
        if self._active_office_path:
            self._set_window_mode('Office 預覽／編輯')
        elif self._pdf_editor is None:
            self._set_window_mode('文件工作區')
        self.render()

    def on_tab_left_click(self, event):
        if self.tabs.identify(event.x, event.y) != 'PDFQuickSign.close':
            return None
        try:
            index = self.tabs.index(f'@{event.x},{event.y}')
        except (tk.TclError, ValueError):
            return None
        self.close_tab(index)
        return 'break'

    def on_tab_middle_click(self, event):
        try:
            index = self.tabs.index(f'@{event.x},{event.y}')
        except (tk.TclError, ValueError):
            return None
        self.close_tab(index)
        return 'break'

    def close_current_tab(self):
        """Toolbar/keyboard: close current tab only."""
        if self.tabs.select() in self._plugin_tabs:
            self.close_tab(self.tabs.index(self.tabs.select()))
        elif self.active in self.files:
            self.close_tab(self.tabs.index(self.files[self.active]['tab']))
        elif self._active_office_path in self.office_files:
            self.close_tab(self.tabs.index(self.office_files[self._active_office_path]['tab']))

    def close_tab(self, index):
        """Close only the chosen tab; keep other tabs and settings untouched."""
        editor_save_requested = False
        if self._pdf_editor is not None:
            try:
                requested_tab = self.tabs.tabs()[index]
            except (IndexError, TypeError, tk.TclError):
                return False
            if requested_tab != self._editing_source_tab:
                self.status.config(text='正在編輯目前 PDF；請先處理目前文件。')
                return False
            # The tab close button is also the direct "discard and close"
            # path. PdfEditorWindow.close() asks once when there are changes,
            # restores shared-canvas bindings, then this method closes the tab.
            editor = self._pdf_editor
            if not editor.close():
                return False
            editor_save_requested = getattr(editor, '_close_requested_save', False)
        try:
            tab = self.tabs.tabs()[index]
        except (IndexError, TypeError, tk.TclError):
            return False
        if tab == self._translation_progress_tab:
            if self._workspace_busy:
                messagebox.showinfo('翻譯進行中', '請等待目前翻譯完成。', parent=self.root)
                return False
            self.tabs.forget(tab)
            self._translation_progress_panel.destroy()
            self._translation_progress_tab = None
            return True
        if tab == self._ocr_progress_tab:
            if self._workspace_busy:
                messagebox.showinfo('OCR 進行中','請等待目前辨識完成。',parent=self.root)
                return False
            self.tabs.forget(tab);self._ocr_progress_panel.destroy();self._ocr_progress_tab=None
            return True
        if tab in self._plugin_tabs:
            return self._close_plugin(tab)
        if tab in self._document_tool_tabs:
            del self._document_tool_tabs[tab]
            self.tabs.forget(tab)
            if not self._document_tool_tabs:
                self._show_document_tool()
                if self._document_workspace is not None:
                    self._document_workspace.close()
                    self._document_workspace = None
                    self._document_workspace_source = None
            return True
        path = next((p for p, item in self.files.items()
                     if str(item['tab']) == tab), None)
        if path is None:
            office_path = next((p for p, item in self.office_files.items()
                                if str(item['tab']) == tab), None)
            if office_path is None:
                return False
            self.tabs.forget(self.office_files[office_path]['tab'])
            del self.office_files[office_path]
            self.on_tab()
            self._notify_plugin_document_changed()
            return True
        item = self.files[path]
        if path in self._autosave_pending:
            self._flush_autosave({path})
        if editor_save_requested and not self._save_interactive(path):
            return False
        if not editor_save_requested and not self._confirm_save_document(path):
            return False
        was_active = path == self.active
        self.tabs.forget(item['tab'])
        item['doc'].close()
        del self.files[path]
        self.last_saved.pop(path, None)
        self.confirmed_outputs.pop(path, None)
        self._autosave_pending.discard(path)
        if not self.files and not self.office_files:
            self.active = None
            self._active_office_path = None
            self.page_preview = None
            self.sig_preview = None
            self.render()
            self.status.config(text='目前沒有開啟的文件。可繼續拖入 PDF／Office 文件。')
            self._update_plugin_toolbar_availability()
        elif was_active:
            self.on_tab()
        self._notify_plugin_document_changed()
        # Closing an inactive tab must not unexpectedly switch current PDF.
        return True

    def _notify_plugin_document_changed(self):
        states = list(self._plugin_tabs.values()) + list(self._plugin_command_runs.values())
        seen = set()
        for state in states:
            service = state.get('service')
            if service and id(service) not in seen:
                seen.add(id(service))
                service.notify_document_changed()

    def _schedule_plugin_document_notice(self):
        if self._plugin_notice_pending:
            return
        self._plugin_notice_pending = True
        def notify():
            self._plugin_notice_pending = False
            self._notify_plugin_document_changed()
        self.root.after_idle(notify)

    def rotate_page(self, degrees):
        if not self.active:
            return
        item = self.files[self.active]
        page = item['doc'][item['page']]
        page.set_rotation((page.rotation + degrees) % 360)
        if degrees % 360:
            item['_plugin_generation'] = item.get('_plugin_generation', 0) + 1
        item['rotation_dirty'] = True
        item['saved'] = False
        self.render()
        if any(item['positions'].values()):
            self._schedule_autosave(self.active)

    def change_page(self, delta):
        if self._pdf_editor is not None:
            self._pdf_editor.step_page(delta)
            return
        if not self.active: return
        f = self.files[self.active]
        f['page'] = max(0, min(len(f['doc'])-1, f['page']+delta))
        self.render()

    def _stamps(self, item, page):
        """A page can hold multiple independent signature placements.

        Existing in-memory V7 placements (one dict per page) are accepted too,
        preventing unexpected breakage in callers and regression tests.
        """
        existing = item['positions'].get(page)
        if existing is None:
            return []
        if isinstance(existing, dict):
            existing = [existing]
            item['positions'][page] = existing
        return existing

    def _selected_index(self, item, page):
        stamps = self._stamps(item, page)
        index = item.setdefault('selected', {}).get(page)
        if isinstance(index, int) and 0 <= index < len(stamps):
            return index
        item['selected'].pop(page, None)
        return None

    def _hit_stamp(self, item, page, xy):
        rect = item['doc'][page].rect
        for i in range(len(self._stamps(item, page)) - 1, -1, -1):
            stamp = self._stamps(item, page)[i]
            sw, sh = self._stamp_dims(stamp)
            dx = (xy[0] - stamp['sx']) * rect.width
            dy = (xy[1] - stamp['sy']) * rect.height
            if sw > 0 and 0 <= dx <= sw and 0 <= dy <= sh:
                return i
        return None

    def _hit_resize_handle(self, item, page, xy):
        """Detect the bottom-right handle of the selected signature in screen pixels."""
        index = self._selected_index(item, page)
        if index is None:
            return False
        stamp = self._stamps(item, page)[index]
        sw, sh = self._stamp_dims(stamp)
        if sw <= 0:
            return False
        rect = item['doc'][page].rect
        scale = self.geom()[4]
        hx = stamp['sx'] * rect.width + sw
        hy = stamp['sy'] * rect.height + sh
        px, py = xy[0] * rect.width, xy[1] * rect.height
        return abs(px-hx)*scale <= 11 and abs(py-hy)*scale <= 11

    def _freeze_stamp_widths(self, profile):
        """A size edit must never retroactively resize another placed signature."""
        default = float(self._profile_spec(profile)['width_mm'])
        for item in self.files.values():
            for placed in item['positions'].values():
                for stamp in (placed if isinstance(placed, list) else [placed]):
                    if stamp.get('profile', '橫簽') == profile and 'width_mm' not in stamp:
                        stamp['width_mm'] = default

    def _resize_stamp_to(self, item, page, stamp, width_mm):
        """Resize the selected group while keeping signature and date on the page."""
        rect = item['doc'][page].rect
        old = self._stamp_width_mm(stamp)
        desired = round(max(10.0, min(120.0, float(width_mm))), 2)
        def fits(width):
            stamp['width_mm'] = width
            left, top, right, bottom = self._stamp_bounds(stamp)
            x, y = stamp['sx']*rect.width, stamp['sy']*rect.height
            eps = 1.5
            return (x+left >= -eps and y+top >= -eps and
                    x+right <= rect.width+eps and y+bottom <= rect.height+eps)
        if not fits(desired):
            if desired <= old or not fits(old):
                stamp['width_mm'] = old
                return old
            low, high = old, desired
            for _ in range(10):
                mid = (low + high) / 2
                if fits(mid): low = mid
                else: high = mid
            desired = round(low, 2)
        stamp['width_mm'] = desired
        return desired

    def _hit_date(self, item, page, xy):
        rect = item['doc'][page].rect
        px, py = xy[0] * rect.width, xy[1] * rect.height
        for i in range(len(self._stamps(item, page))-1, -1, -1):
            stamp = self._stamps(item, page)[i]
            geom = self._date_geometry(stamp)
            if not geom: continue
            dx, dy, dw, dh, *_ = geom
            x = stamp['sx'] * rect.width + dx
            y = stamp['sy'] * rect.height + dy
            if x-2 <= px <= x+dw+2 and y-2 <= py <= y+dh+2:
                return i
        return None

    def _clamp_stamp(self, item, page, xy, stamp=None):
        rect = item['doc'][page].rect
        if stamp is None:
            stamp = {'profile':self.profile_choice.get()}
        left,top,right,bottom = self._stamp_bounds(stamp)
        # A larger object than the page is rejected on export, never silently
        # clipped or stretched to fit.
        if right-left > rect.width or bottom-top > rect.height:
            return 0.0,0.0
        max_x = 1-right/rect.width
        min_x = -left/rect.width
        max_y = 1-bottom/rect.height
        min_y = -top/rect.height
        return (min(max(float(xy[0]),min_x),max_x),
                min(max(float(xy[1]),min_y),max_y))

    def delete_selected(self, event=None):
        """Delete one selected stamp, without affecting adjacent stamps."""
        # Keep Delete / Backspace normal while users edit text fields,
        # but allow deleting the selected stamp when focus is on a readonly Combobox.
        if event is not None:
            w = getattr(event, 'widget', None)
            if isinstance(w, ttk.Combobox):
                try:
                    if str(w.cget('state')) != 'readonly':
                        return None
                except tk.TclError:
                    return None
            elif isinstance(w, (tk.Entry, ttk.Entry, tk.Spinbox, ttk.Spinbox, tk.Text)):
                return None
        if not self.active or self.active not in self.files:
            return 'break'
        item = self.files[self.active]
        page = item['page']
        index = self._selected_index(item, page)
        if index is None:
            self.status.config(text='請先點選要刪除的簽名，再按「刪除選取簽名」或 Delete。')
            return 'break'
        stamps = self._stamps(item, page)
        stamps.pop(index)
        if stamps:
            item['selected'][page] = min(index, len(stamps)-1)
        else:
            item['positions'].pop(page, None)
            item['selected'].pop(page, None)
        item['saved'] = False
        self.dragging = None
        self.render()
        if hasattr(self, 'canvas') and self.canvas.winfo_exists():
            self.canvas.focus_set()
        self.status.config(text='已刪除選取的簽名／印章。')
        if any(item['positions'].values()):
            self._schedule_autosave(self.active)
        return 'break'

    def clear_page(self):
        if self.active:
            item = self.files[self.active]
            page = item['page']
            if page in item['positions']:
                item['positions'].pop(page, None)
                item.setdefault('selected', {}).pop(page, None)
                item['saved'] = False
                self.dragging = None
                self.render()
                if any(item['positions'].values()):
                    self._schedule_autosave(self.active)

    def center_date(self):
        if not self.active: return
        item = self.files[self.active]
        if not self._stamps(item, item['page']): return
        self.date_dx.set(12); self.date_dy.set(6)
        self.render()

    def geom(self):
        f = self.files[self.active]
        rect = f['doc'][f['page']].rect
        cw = max(100, self.canvas.winfo_width() - 18)
        ch = max(100, self.canvas.winfo_height() - 18)
        scale = min(cw / rect.width, ch / rect.height, 2.0) if self.fit else self.zoom
        w, h = rect.width * scale, rect.height * scale
        x, y = max(10, (cw - w) / 2), max(10, (ch - h) / 2)
        return x, y, w, h, scale

    def signature_dims(self):
        return self._stamp_dims({'profile': self.profile_choice.get()})

    def render(self):
        # The shared Canvas is exclusively painted by the active mode.
        if self._pdf_editor is not None:
            return
        if self._drawing: return
        self._drawing = True
        try:
            old_mini = getattr(self, '_canvas_mini_bar', None)
            if old_mini is not None:
                try:
                    old_mini.destroy()
                except tk.TclError:
                    pass
                self._canvas_mini_bar = None
            self.canvas.delete('all')
            if not self.active or self.active not in self.files:
                self.page_number.set('—')
                self.page_total.set('/ —')
                cw, ch = max(400,self.canvas.winfo_width()), max(340,self.canvas.winfo_height())
                p = THEME_PALETTES.get(self.theme_choice.get(), THEME_PALETTES['清爽藍'])
                # A subtle dotted stage, painted only for the empty state.
                for ix in range(14, cw, 24):
                    for iy in range(12, ch, 24):
                        self.canvas.create_oval(ix, iy, ix+1, iy+1, fill=p['edge'], outline='')
                midx, midy = cw/2, ch/2
                self.canvas.create_rectangle(midx-225,midy-105,midx+225,midy+105,
                                             fill=p['stage'], outline=p['stage_edge'], width=2,dash=(7,5))
                self.canvas.create_text(midx,midy-54, text='＋',fill=p['accent'],
                                        font=('Segoe UI',30,'bold'))
                self.canvas.create_text(midx,midy-8, text='拖曳 PDF／Office 到這裡',fill=p['stage_text'],
                                        font=('Microsoft JhengHei UI',16,'bold'))
                self.canvas.create_text(midx,midy+29,
                                        text='或點上方「開啟」／「檔案 → Outlook 匯入」',
                                        fill=p['stage_hint'],font=('Microsoft JhengHei UI',10))
                self.canvas.create_text(midx,midy+65,text='支援多份文件分頁切換，數位簽章另存新檔',
                                        fill=p['success_fg'],font=('Microsoft JhengHei UI',9))
                return
            item = self.files[self.active]
            page = item['page']
            x, y, w, h, scale = self.geom()
            stamps = self._stamps(item, page)
            preview = self.compose_page_image(item['doc'], page, stamps, scale, validate=False)
            self.page_preview = ImageTk.PhotoImage(preview)
            self.canvas.create_image(x, y, image=self.page_preview, anchor='nw')
            self.canvas.create_rectangle(x, y, x + preview.width, y + preview.height, outline='#72819c', width=1)
            selected = self._selected_index(item, page)
            if selected is not None:
                pos = stamps[selected]
                sw, sh = self._stamp_dims(pos)
                sx = x + pos['sx'] * w
                sy = y + pos['sy'] * h
                self.canvas.create_rectangle(sx - 2, sy - 2, sx + sw*scale + 2, sy + sh*scale + 2,
                                             outline='#2f84ff', width=2, dash=(4, 3))
                hx, hy = sx + sw*scale, sy + sh*scale
                self.canvas.create_rectangle(hx-6, hy-6, hx+6, hy+6,
                                             outline='#1b65d4', fill='#f6faff', width=2,
                                             tags=('signature-resize-handle',))
                geom = self._date_geometry(pos, scale)
                if geom:
                    dx,dy,tw,th,*_ = geom
                    bx = sx + dx*scale
                    by = sy + dy*scale
                    self.canvas.create_rectangle(bx-2,by-2,bx+tw*scale+2,by+th*scale+2,
                                                 outline='#4c91e6',dash=(3,3))
                # Floating on-canvas mini-toolbar for quick edit / date toggle / delete
                mini = tk.Frame(self.canvas, bg='#245E9F', bd=0, padx=2, pady=2)
                self._canvas_mini_bar = mini
                pos_spec = self._stamp_profile(pos)
                if pos_spec.get('stamp_kind', 'image') in ('round', 'round_date', 'rect', 'text', 'hybrid'):
                    tk.Button(mini, text='改字', command=self._edit_selected_stamp_text,
                              bg='#F7FAFF', fg='#172B46', activebackground='#D6E6FA',
                              relief='flat', bd=0, padx=5, pady=1, cursor='hand2',
                              font=('Microsoft JhengHei UI', 8, 'bold')).pack(side='left', padx=1)
                date_lbl = '隱藏日期' if pos_spec.get('date_enabled', True) else '顯示日期'
                tk.Button(mini, text=date_lbl, command=self._toggle_selected_stamp_date,
                          bg='#F7FAFF', fg='#172B46', activebackground='#D6E6FA',
                          relief='flat', bd=0, padx=5, pady=1, cursor='hand2',
                          font=('Microsoft JhengHei UI', 8, 'bold')).pack(side='left', padx=1)
                tk.Button(mini, text='✕ 刪除', command=self.delete_selected,
                          bg='#AC475C', fg='#FFFFFF', activebackground='#C65A72',
                          activeforeground='#FFFFFF', relief='flat', bd=0, padx=5, pady=1,
                          cursor='hand2', font=('Microsoft JhengHei UI', 8, 'bold')).pack(side='left', padx=1)
                mini_y = max(4, sy - 28) if sy >= 32 else sy + sh * scale + 6
                self.canvas.create_window(max(4, sx), mini_y, window=mini, anchor='nw',
                                          tags=('signature-mini-bar',))
            self.canvas.configure(scrollregion=(0, 0, max(x+w+12, self.canvas.winfo_width()),
                                                max(y+h+12, self.canvas.winfo_height())))
            self.zoom_label.config(text=f'{round(scale*100)}%')
            self.page_number.set(str(page + 1))
            self.page_total.set(f'/ {len(item["doc"])}')
            count = sum(len(self._stamps(item, i)) for i in item['positions'])
            self.status.config(text=(f'{os.path.basename(self.active)}  |  第 {page+1}/{len(item["doc"])} 頁'
                                     f'  |  本頁 {len(stamps)} 筆／全文 {count} 筆簽名'
                                     ''))
        except (ValueError, tk.TclError) as exc:
            try: self.status.config(text=f'預覽錯誤：{exc}')
            except tk.TclError: pass
        finally:
            self._drawing = False
            self._schedule_plugin_document_notice()

    def norm(self, e):
        x, y, w, h, _ = self.geom()
        px, py = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
        return ((px-x)/w, (py-y)/h) if x<=px<=x+w and y<=py<=y+h else None

    def on_canvas_context(self, event):
        # Native right-click menu for the signing canvas. The PDF editor
        # temporarily borrows the same widget and replaces this binding.
        if getattr(self, '_pdf_editor', None) is not None:
            return 'break'
        menu=tk.Menu(self.canvas,tearoff=False,font=('Microsoft JhengHei UI',10))
        if self.active and self.active in self.files:
            item=self.files[self.active]
            if 'doc' in item and item['doc'] is not None:
                page=item['page']
                xy=self.norm(event)
                hit=None
                if xy is not None:
                    hit=self._hit_stamp(item,page,xy)
                    if hit is None:
                        hit=self._hit_date(item,page,xy)
                if hit is not None:
                    item['selected'][page]=hit
                    self.render()
                    menu.add_command(label='簽名｜拖曳移動／右下角縮放',state='disabled')
                    menu.add_command(label='刪除目前簽名  Delete',command=self.delete_selected)
                    menu.add_separator()
                menu.add_command(label='顯示 PDF 編輯工具列',command=self.open_pdf_editor)
                tools_menu=tk.Menu(menu,tearoff=False)
                menu.add_cascade(label='文件工具',menu=tools_menu)
                plugin_context = tk.Menu(tools_menu, tearoff=False)
                tools_menu.add_cascade(label='外掛文件命令', menu=plugin_context)
                plugin_context.configure(postcommand=lambda:self._populate_plugin_commands(plugin_context, None, 'context'))
                menu.add_command(label='數位簽章',command=self.sign_active_document)
                menu.add_separator()
                menu.add_command(label='儲存目前文件  Ctrl+S',command=self.save_current)
            else:
                menu.add_command(label='Office 數位簽章',command=self.sign_active_document)
                menu.add_separator()
        menu.add_command(label='開啟文件',command=self.pick_files)
        try:
            menu.tk_popup(event.x_root,event.y_root)
        finally:
            menu.grab_release()
        return 'break'

    def on_press(self, e):
        self._clear_placement_preview()
        if not self.active:
            return
        self.canvas.focus_set()
        xy = self.norm(e)
        if xy is None:
            return
        item = self.files[self.active]
        page = item['page']
        stamps = self._stamps(item, page)
        placing = self._placement_armed and self.mode.get() != 'date'
        if self.mode.get() != 'date' and self._hit_resize_handle(item, page, xy):
            index = self._selected_index(item, page)
            selected = stamps[index]
            self._freeze_stamp_widths(selected.get('profile', '橫簽'))
            self._resize_changed = False
            self.dragging = 'resize'
            self.render()
            return
        selection = self._hit_stamp(item, page, xy)
        date_selection = self._hit_date(item, page, xy)
        # Hold Shift while an armed stamp tool is active to force placing a new
        # stamp directly on top of an existing one; normal clicks select/move/resize.
        if placing and bool(getattr(e, 'state', 0) & 0x0001):
            selection = None
            date_selection = None
        if selection is None and date_selection is None and not self._placement_armed:
            item.setdefault('selected', {}).pop(page, None)
            self.render()
            self.canvas.scan_mark(e.x, e.y)
            self.dragging = 'pan'
            self.canvas.configure(cursor='fleur')
            self.status.config(text='拖曳頁面中（上下左右皆可移動）；或從「簽署」選擇放置簽名。')
            return
        if selection is None and date_selection is None and self.signature is None:
            if self.stamp_kind.get() in ('image', 'hybrid'):
                self.status.config(text='尚未設定簽名 PNG 圖片，請選擇簽名圖或改用蓋章／打勾／打叉。')
                messagebox.showinfo('尚未設定簽名圖', '請先選擇目前 Profile 的簽名 PNG 圖片，或改用「蓋章／打勾／打叉」。', parent=self.root)
                self.pick_signature()
                return
            self.restore_signature()
            if self.signature is None:
                self.status.config(text='請先設定目前 Profile 的簽章樣式。')
                return
        # Clicking an existing signature makes its own profile and settings editable.
        targeted = date_selection if date_selection is not None else selection
        if targeted is not None:
            target_stamp = stamps[targeted]
            target_profile = target_stamp.get('profile', '橫簽')
            if target_profile in self.profiles and target_profile != self.profile_choice.get():
                self._apply_profile(target_profile)
                self.setting_changed('profile_switch')
            self._applying_profile = True
            try:
                if 'width_mm' in target_stamp:
                    self.width_mm.set(float(target_stamp['width_mm']))
                if 'date_dx' in target_stamp:
                    self.date_dx.set(float(target_stamp['date_dx']))
                if 'date_dy' in target_stamp:
                    self.date_dy.set(float(target_stamp['date_dy']))
                if 'date_enabled' in target_stamp:
                    self.date_enabled.set(bool(target_stamp['date_enabled']))
                if 'date_font_size' in target_stamp:
                    self.date_font_size.set(int(target_stamp['date_font_size']))
            except (tk.TclError, ValueError, TypeError):
                pass
            finally:
                self._applying_profile = False
        # Hit-testing usually chooses the object under the pointer. When the
        # date overlaps the signature, this single checkbox disambiguates.
        date_drag = ((date_selection is not None and selection is None)
                     or self.mode.get() == 'date')
        if date_drag:
            if not stamps:
                self.status.config(text='請先點空白處放置一筆簽名，再調整日期位置。')
                return
            if date_selection is not None:
                selection = date_selection
            elif selection is None:
                selection = self._selected_index(item, page)
                if selection is None:
                    self.status.config(text='請先點選一筆簽名，再拖曳日期。')
                    return
            item['selected'][page] = selection
            anchor = stamps[selection]
            rect = item['doc'][page].rect
            date_geom = self._date_geometry(anchor)
            offset_x = date_geom[0] if date_geom else 0.0
            offset_y = date_geom[1] if date_geom else 0.0
            date_x = anchor['sx'] + offset_x / rect.width
            date_y = anchor['sy'] + offset_y / rect.height
            if self.mode.get() == 'date' and date_selection is None:
                ratio = self._stamp_scale(anchor)
                anchor['date_offset_x'] = ((xy[0] - anchor['sx']) * rect.width) / ratio
                anchor['date_offset_y'] = ((xy[1] - anchor['sy']) * rect.height) / ratio
                self.drag_offset = (0.0, 0.0)
            else:
                self.drag_offset = (xy[0]-date_x,xy[1]-date_y)
            self.dragging = 'date'
        else:
            if selection is None:
                stamp = self._new_stamp_snapshot()
                stamp['sx'], stamp['sy'] = self._clamp_stamp(
                    item, page, xy, stamp=stamp)
                stamps.append(stamp)
                keep_armed = bool(getattr(e, 'state', 0) & 0x0001)
                self._placement_armed = keep_armed
                self._set_active_placement_tool(self.stamp_kind.get() if keep_armed else None)
                item['positions'][page] = stamps
                selection = len(stamps) - 1
                item['saved'] = False
                if keep_armed:
                    self.status.config(text='已放置（Shift 連續放置中）；點空白處可繼續放置。')
                else:
                    self.canvas.configure(cursor='arrow')
                    self.status.config(text='已放置並切回選取模式：可拖曳移動、右下角縮放或按 Delete 刪除（按住 Shift 可連續放置）。')
            item['selected'][page] = selection
            anchor = stamps[selection]
            self.drag_offset = (xy[0] - anchor['sx'], xy[1] - anchor['sy'])
            self.dragging = 'signature'
        # Selecting an existing stamp does not make a saved PDF dirty.
        self.render()

    def on_move(self, e):
        if not self.dragging or not self.active:
            return
        if self.dragging == 'pan':
            self.canvas.scan_dragto(e.x, e.y, gain=1)
            return
        xy = self.norm(e)
        if xy is None and self.dragging == 'resize':
            x, y, w, h, _ = self.geom()
            xy = ((self.canvas.canvasx(e.x)-x)/w,
                  (self.canvas.canvasy(e.y)-y)/h)
        if xy is None:
            return
        item = self.files[self.active]
        page = item['page']
        index = self._selected_index(item, page)
        if index is None:
            return
        stamp = self._stamps(item, page)[index]
        if self.dragging == 'resize':
            rect = item['doc'][page].rect
            desired = (xy[0]-stamp['sx'])*rect.width*25.4/72.0
            old_width = self._stamp_width_mm(stamp)
            new_width = self._resize_stamp_to(item, page, stamp, desired)
            if abs(new_width-old_width) > .01:
                self._resize_changed = True
                item['saved'] = False
                self.render()
            return
        if self.dragging == 'date':
            rect = item['doc'][page].rect
            box = self._date_geometry(stamp)
            if box:
                target_dx = (xy[0]-self.drag_offset[0]-stamp['sx'])*rect.width
                target_dy = (xy[1]-self.drag_offset[1]-stamp['sy'])*rect.height
                ratio = self._stamp_scale(stamp)
                stamp['date_offset_x'] = target_dx / ratio
                stamp['date_offset_y'] = target_dy / ratio
        else:
            stamp['sx'], stamp['sy'] = self._clamp_stamp(
                item, page, (xy[0] - self.drag_offset[0],
                             xy[1] - self.drag_offset[1]), stamp=stamp)
        item['saved'] = False
        self.render()

    def on_pointer_motion(self, event):
        if not self.active or self.dragging:
            return
        self._clear_placement_preview()
        xy = self.norm(event)
        if xy is None:
            cursor = 'arrow'
        else:
            item = self.files[self.active]
            page = item['page']
            hit = self._hit_stamp(item, page, xy) is not None
            date_hit = self._hit_date(item, page, xy) is not None
            if self.mode.get() != 'date' and self._hit_resize_handle(item, page, xy):
                cursor = 'sizing'
            elif hit or date_hit:
                cursor = 'fleur'
            elif self._placement_armed and self.mode.get() != 'date':
                cursor = 'crosshair'
                x, y, w, h, scale = self.geom()
                snap = self._new_stamp_snapshot()
                sw, sh = self._stamp_dims(snap)
                if sw > 0 and sh > 0:
                    cx, cy = self._clamp_stamp(item, page, xy, stamp=snap)
                    px0, py0 = x + cx * w, y + cy * h
                    px1, py1 = px0 + sw * scale, py0 + sh * scale
                    label = self._stamp_kind_labels().get(snap.get('stamp_kind', 'image'), '簽章')
                    self.canvas.create_rectangle(
                        px0, py0, px1, py1,
                        outline='#245E9F', width=2, dash=(5, 3),
                        tags=('placement-preview',))
                    self.canvas.create_rectangle(
                        px0, max(2, py0 - 20), px0 + max(82, len(label) * 14 + 34), max(20, py0 - 2),
                        fill='#245E9F', outline='', tags=('placement-preview',))
                    self.canvas.create_text(
                        px0 + 6, max(11, py0 - 11), text=f'點選放置：{label}',
                        anchor='w', fill='#FFFFFF', font=('Microsoft JhengHei UI', 8, 'bold'),
                        tags=('placement-preview',))
            else:
                cursor = 'arrow'
        if self.canvas.cget('cursor') != cursor:
            self.canvas.configure(cursor=cursor)

    def _date_font(self, scale, font_size=None):
        size = max(1, round(float(font_size if font_size is not None else self.date_font_size.get()) * scale))
        candidates = ([
            'C:/Windows/Fonts/msjh.ttc', 'C:/Windows/Fonts/msyh.ttc',
            'C:/Windows/Fonts/arial.ttf',
        ] if os.name == 'nt' else [
            '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
            '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
        ])
        for name in candidates:
            try: return ImageFont.truetype(name, size)
            except OSError: pass
        return ImageFont.load_default()

    def compose_page_image(self, doc, index, positions, scale, validate=False):
        """Keep every placed stamp's orientation/profile when previewing/exporting."""
        page = doc[index]
        rect = page.rect
        pdf = _pdf_engine()
        pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale),
                              colorspace=pdf.csRGB, alpha=False)
        canvas = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        if not positions:
            return canvas
        if isinstance(positions, dict):
            positions = [positions]
        drawer = ImageDraw.Draw(canvas)
        for stamp_no, pos in enumerate(positions, 1):
            spec = self._stamp_profile(pos)
            sign_img = self._stamp_image(pos)
            if sign_img is None:
                if validate:
                    raise ValueError(f'第 {index+1} 頁第 {stamp_no} 筆簽名圖片不存在，Profile：{pos.get("profile", "橫簽")}')
                continue
            sw, sh = self._stamp_dims(pos)
            sign = sign_img.resize((max(1, round(sw * scale)),
                                     max(1, round(sh * scale))), Image.Resampling.LANCZOS)
            sx, sy = float(pos['sx']) * rect.width, float(pos['sy']) * rect.height
            if validate and (sx < 0 or sy < 0 or sx + sw > rect.width + 0.01
                             or sy + sh > rect.height + 0.01):
                raise ValueError(f'第 {index+1} 頁第 {stamp_no} 筆簽名超出可見頁面')
            canvas.paste(sign, (round(sx * scale), round(sy * scale)), sign)
            date_text = self._stamp_date_text(pos)
            geom = self._date_geometry_in_page(pos, rect, pos['sx'], pos['sy'], scale)
            if geom:
                dx_rel,dy_rel,txt_w,txt_h,font,bounds = geom
                dx,dy = sx+dx_rel,sy+dy_rel
                if validate and (dx < 0 or dy < 0 or dx+txt_w > rect.width + .01
                                 or dy+txt_h > rect.height + .01):
                    raise ValueError(f'第 {index+1} 頁第 {stamp_no} 筆日期超出可見頁面')
                drawer.text((round(dx*scale)-bounds[0],round(dy*scale)-bounds[1]),
                            date_text,font=font,fill=self._stamp_ink(spec))
        return canvas

    def build_page(self, doc, index, pos):
        # Signed pages are intentionally flattened to avoid leaving an
        # independently extractable signature PNG. Default 300 DPI; selectable
        # 600 DPI for fine scanned content. Unsigned pages stay untouched.
        # 1 PDF point = 1/72 inch, independent of GUI zoom.
        dpi=_recommended_export_dpi(doc[index]) if self.export_dpi_auto.get() else self.export_dpi.get()
        img = self.compose_page_image(doc, index, pos,
                                      float(dpi) / 72.0,
                                      validate=True)
        buffer = io.BytesIO()
        img.save(buffer, format='PNG')
        return buffer.getvalue()

    def save_one(self, path):
        """Write a signed PDF atomically; repeat edits update this job's file."""
        # Existing verified signoffs must never be exported as a plain draft:
        # the normal rasterizing path would discard the signed evidence ledger.
        from signoff_v2 import has_v2_evidence
        from parallel_merge import is_parallel
        if is_parallel(path):
            return '這是已合併的平行會簽證據 PDF，不可透過一般儲存改動；若需封存，請使用 Adobe CA 數位簽章'
        if has_v2_evidence(path):
            return '這份 PDF 已有階段簽署證據，請使用「簽名 → 階段簽署留證」，不可另存為無證據草稿'
        from adobe_signature import count_adobe_signatures
        if count_adobe_signatures(path):
            return '這份 PDF 已有 Adobe 標準數位簽章，不可重新繪製輸出；請使用「Adobe CA 數位簽章（可多人追加）」'
        f = self.files[path]
        has_stamps = any(f['positions'].values())
        if not has_stamps and not (f.get('unsigned_edit_document') or f.get('rotation_dirty')):
            return '尚未放置簽名'
        if not self.output_dir.get().strip():
            return '尚未設定儲存目錄'
        folder = os.path.abspath(os.path.expanduser(self.output_dir.get().strip()))
        os.makedirs(folder, exist_ok=True)

        # Reuse *only this open document's* previous output. Other documents,
        # previous runs and concurrent processes must never be overwritten.
        old = self.last_saved.get(path)
        target = (old if old and os.path.isfile(old)
                  and os.path.normcase(os.path.dirname(os.path.abspath(old)))
                  == os.path.normcase(folder) else None)
        if f['saved'] and target:
            self._autosave_pending.discard(path)
            return None

        # Filename shows local calendar date + hour + minute. If two documents
        # share a name within the same minute, a numeric suffix prevents clashes.
        if target is None:
            stem = os.path.splitext(os.path.basename(f.get('display_name') or path))[0]
            timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M')
            candidate = f"{stem}_{'已簽名' if has_stamps else '已編輯'}_{timestamp}.pdf"
            target = os.path.join(folder, candidate)
        if os.path.normcase(os.path.abspath(target)) == os.path.normcase(os.path.abspath(path)):
            return '輸出路徑與原檔相同，禁止覆蓋原檔'

        result = _pdf_engine().open()
        tmp_path = None
        reserved = False
        try:
            for i in range(len(f['doc'])):
                if not f['positions'].get(i):
                    result.insert_pdf(f['doc'], from_page=i, to_page=i)
                else:
                    png_data = self.build_page(f['doc'], i, f['positions'][i])
                    page = result.new_page(width=f['doc'][i].rect.width,
                                           height=f['doc'][i].rect.height)
                    page.insert_image(page.rect, stream=png_data)
            fd, tmp_path = tempfile.mkstemp(prefix='.PDFQuickSign_', suffix='.pdf', dir=folder)
            os.close(fd)
            result.save(tmp_path, garbage=4, deflate=True)
            # Reserve a fresh destination atomically to avoid overwriting an
            # older signed PDF even when two instances run simultaneously.
            if old != target or not os.path.isfile(target):
                base, ext = os.path.splitext(target)
                number = 2
                while True:
                    try:
                        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                        os.close(fd)
                        reserved = True
                        break
                    except FileExistsError:
                        target = f'{base}_{number:02d}{ext}'
                        number += 1
            os.replace(tmp_path, target)
            tmp_path = None
            reserved = False
        except Exception:
            if reserved:
                try: os.unlink(target)
                except OSError: pass
            raise
        finally:
            result.close()
            if tmp_path and os.path.exists(tmp_path):
                try: os.unlink(tmp_path)
                except OSError: pass
        f['saved'] = True
        self._autosave_pending.discard(path)
        self.last_saved[path] = target
        f['rotation_dirty'] = False
        self._schedule_plugin_document_notice()
        return None

    @staticmethod
    def _mail_field(mail, name):
        try:
            value = getattr(mail, name)
            if value is None:
                return None
            return str(value)[:1024]
        except Exception:
            return None

    def _mail_audit_context(self, path):
        """Optional provenance: no mailbox lookup for ordinary local PDF files."""
        session = self.outlook_session
        if not session or path not in session[2]:
            return None
        entry_id, store_id, _paths = session
        import hashlib
        data = {'source': 'classic_outlook_selected_mail',
                'entry_id_sha256': hashlib.sha256(entry_id.encode('utf-8')).hexdigest(),
                'store_id_sha256': hashlib.sha256(store_id.encode('utf-8')).hexdigest()}
        try:
            from outlook_bridge import get_mail
            mail = get_mail(entry_id, store_id)
            for property_name, key in (
                    ('SenderEmailAddress', 'from'), ('To', 'to'), ('CC', 'cc'),
                    ('SentOn', 'sent_on_outlook_local'),
                    ('ReceivedTime', 'received_on_outlook_local')):
                value = self._mail_field(mail, property_name)
                if value:
                    data[key] = value
            try:
                value = mail.PropertyAccessor.GetProperty(
                    'http://schemas.microsoft.com/mapi/proptag/0x1035001F')
                if value:
                    data['internet_message_id'] = str(value)[:1024]
            except Exception:
                pass
        except Exception as exc:
            # Signing a valid local PDF never depends on Outlook being online.
            data['source_detail_status'] = 'mail_not_accessible_during_confirmation'
            logging.info('Outlook source details unavailable for audit: %s', exc)
        return data

    def _make_sequential_draft(self, path, item):
        """Apply only *new* visible stamps to a signed PDF, keeping all attachments.

        Unlike save_one(), this does not recreate the PDF from pages or erase
        prior attestation attachments. No pre-existing signature image is moved.
        """
        import io
        import pymupdf
        from PIL import Image, ImageDraw
        src = item['doc']
        fd, draft = tempfile.mkstemp(prefix='.pdfqs_append_', suffix='.pdf')
        os.close(fd)
        try:
            with pymupdf.open(path) as pdf:
                if any(page.rotation for page in pdf):
                    raise ValueError('追加多人簽署暫不支援旋轉頁面；避免簽名位置錯誤，請先從未簽署原稿調整方向')
                if item.get('rotation_dirty'):
                    raise ValueError('已有簽署歷程的 PDF 不允許更改頁面旋轉角度')
                for index in item['positions']:
                    page = pdf[index]
                    size = page.rect
                    for pos in self._stamps(item, index):
                        sign_img = self._stamp_image(pos)
                        if sign_img is None:
                            raise ValueError(f'第 {index+1} 頁簽名圖片不存在')
                        sw, sh = self._stamp_dims(pos)
                        x, y = float(pos['sx']) * size.width, float(pos['sy']) * size.height
                        if x < 0 or y < 0 or x + sw > size.width + .01 or y + sh > size.height + .01:
                            raise ValueError(f'第 {index+1} 頁的簽名超出頁面')
                        stream = io.BytesIO()
                        sign_img.save(stream, format='PNG')
                        page.insert_image(pymupdf.Rect(x, y, x+sw, y+sh),
                                          stream=stream.getvalue(), overlay=True)
                        geom = self._date_geometry_in_page(
                            pos, size, pos['sx'], pos['sy'], scale=3)
                        if geom:
                            text = self._stamp_date_text(pos)
                            dx_rel,dy_rel,dw,dh,font,bounds = geom
                            dx,dy = x+dx_rel,y+dy_rel
                            if dx < 0 or dy < 0 or dx+dw > size.width+.01 or dy+dh > size.height+.01:
                                raise ValueError(f'第 {index+1} 頁日期超出頁面')
                            # Render at 3 pixels per PDF point, then insert at
                            # the same physical point box used by page preview.
                            label = Image.new('RGBA',(max(1,round(dw*3)),max(1,round(dh*3))),
                                              (0,0,0,0))
                            ImageDraw.Draw(label).text((-bounds[0],-bounds[1]),text,
                                font=font,fill=self._stamp_ink(self._stamp_profile(pos)))
                            stream = io.BytesIO()
                            label.save(stream,format='PNG')
                            page.insert_image(pymupdf.Rect(dx,dy,dx+dw,dy+dh),
                                              stream=stream.getvalue(),overlay=True)
                pdf.save(draft, garbage=0, deflate=True)
            return draft
        except Exception:
            os.unlink(draft)
            raise

    def confirm_document_signoff(self):
        """Record intermediate signing evidence without prematurely sealing PDF /Sig."""
        if not self.active or self.active not in self.files:
            messagebox.showwarning('尚未開啟文件', '請先開啟 PDF。', parent=self.root)
            return
        path = self.active
        item = self.files[path]
        from parallel_merge import is_parallel
        if is_parallel(path):
            messagebox.showwarning('平行會簽已合併',
                '這份 PDF 已包含多個獨立簽署分支，不可再加入新的可見簽名或改寫原稿。\n'
                '若需最終封存，請使用「Adobe CA 數位簽章（可多人追加）」。',
                parent=self.root)
            return
        from adobe_signature import count_adobe_signatures
        if count_adobe_signatures(path):
            # No page re-rendering after a native PDF signature: that would
            # invalidate previous signers' signed revision.
            if any(item['positions'].values()):
                messagebox.showerror('已含 Adobe 數位簽章',
                    '此 PDF 已有憑證簽章，不得再新增可見圖片或重建頁面。\n'
                    '如需多人追加，請取消目前新增的圖片簽名，再用「Adobe CA 數位簽章（可多人追加）」。',
                    parent=self.root)
                return
            self.seal_for_adobe(source_path=path)
            return
        if not any(item['positions'].values()):
            messagebox.showwarning('尚未簽名', '請先在 PDF 上放置這一次的新簽名。', parent=self.root)
            return
        try:
            from audit_evidence import windows_logon_identity
            from signoff_v2 import has_v2_evidence
            from certificate_gateway import WindowsCertificateBackend
            identity = windows_logon_identity()
            ca = WindowsCertificateBackend()
            available = ca.eligibility()
            if available['status'] == 'ready':
                mode = '個人 CA 憑證數位簽章（如有 PIN，Windows 可能詢問）'
            elif available['status'] == 'no_certificate':
                mode = 'Windows AD 登入紀錄（不具獨立數位簽章）'
            else:
                raise RuntimeError('CA 憑證檢查異常，為避免靜默降級已停止：' + available.get('message', ''))
            sequential = has_v2_evidence(path)
            from signoff_v2 import verify_evidence_pdf as verify_v2
            if sequential:
                prior = verify_v2(path, ca_backend=ca)
                if not prior['valid']:
                    raise ValueError('前一位簽署的證據無效，不允許追加簽名：' + prior['message'])
                prior_count = len(prior['events'])
            else:
                prior_count = 0
        except Exception as exc:
            messagebox.showerror('身分／憑證／舊證據檢查失敗', str(exc), parent=self.root)
            return
        action = simpledialog.askstring('簽署意圖',
            '請選擇或輸入本次簽署意圖，例如：已審閱、審核同意、核准。',
            initialvalue='已審閱並同意', parent=self.root)
        if not action:
            self.status.config(text='已取消階段簽署；可儲存可見簽名並回覆，或退回原件。')
            return
        answer = messagebox.askyesno('確認階段簽署（未封存）',
            f'文件：{os.path.basename(path)}\n'
            f'Windows 帳號：{identity["account"]}\n'
            f'身分來源：{mode}\n'
            f'已存在簽署：{prior_count} 人次\n'
            f'本次簽署意圖：{action}\n\n'
            '確認您已審閱當前文件，並追加獨立的簽署證據？\n'
            '簽署後將產生新的 PDF，不覆寫來源；證據不顯示在頁面。\n\n'
            '註：本階段僅建立個人簽署證據，不會自動加入 Adobe PDF /Sig；\n'
            '最後封存請另外選「最終／獨立數位簽章」。'
            'AD 備援僅是 Windows 登入工作階段紀錄。', parent=self.root)
        if not answer:
            self.status.config(text='已取消階段簽署；Outlook 回覆功能仍可使用。')
            return
        draft_tmp = None
        try:
            from signoff_v2 import create_signed_pdf
            if sequential:
                draft_tmp = self._make_sequential_draft(path, item)
            else:
                if not item['saved'] or not self.last_saved.get(path) or not os.path.isfile(self.last_saved[path]):
                    error = self.save_one(path)
                    if error:
                        raise RuntimeError(error)
                draft_tmp = self.last_saved[path]
            output, method = create_signed_pdf(draft_tmp, path, self.output_dir.get(),
                                    identity, action, mail=self._mail_audit_context(path), ca_backend=ca)
            # Do not append Adobe /Sig here: other colleagues may still need to
            # add visible stamps before the final digital sealing operation.
            self.confirmed_outputs[path] = (output, self._signoff_revision(path))
            self.status.config(text=f'階段簽署已留證（未進行 Adobe 封存）：第 {prior_count+1} 筆／{method}')
            messagebox.showinfo('階段簽署完成（尚未 Adobe 封存）',
                    f'已建立：{output}\n\n簽署方式：{method}\n' +
                    ('個人 CA 簽署證據已保留，但不會顯示為 Adobe PDF /Sig。\n' if available['status'] == 'ready' else 'AD 紀錄不會顯示在 Adobe 簽名面板。\n') +
                    '若需下一位簽署，直接將此 PDF 傳給對方，請對方使用 PDFQuickSign 開啟追加。\n'
                    '所有人簽完後，再選「最終／獨立數位簽章」封存。\n'
                    '稽核時選「輸出 → 查驗 PDF 內嵌稽核證據」。', parent=self.root)
        except Exception as exc:
            logging.exception('Multi-party signoff failed')
            messagebox.showerror('正式簽署失敗', str(exc), parent=self.root)
        finally:
            if sequential and draft_tmp and os.path.isfile(draft_tmp):
                try: os.unlink(draft_tmp)
                except OSError: pass

    def seal_for_adobe(self, source_path=None):
        """Append one personal CA approval, preserving every prior PDF /Sig."""
        try:
            if source_path:
                path = os.path.abspath(source_path)
            elif self.active and self.active in self.files:
                item = self.files[self.active]
                if item.get('rotation_dirty'):
                    raise ValueError('目前有尚未處理的頁面旋轉，停止簽署，避免簽到舊版本。')
                path = self.active
                if any(item['positions'].values()):
                    if not item['saved']:
                        error = self.save_one(path)
                        if error:
                            raise ValueError('目前可見簽名尚未成功儲存，停止 CA 簽署：' + error)
                    path = self.last_saved.get(path)
                    if not path or not os.path.isfile(path):
                        raise RuntimeError('目前可見簽名的輸出檔找不到，停止 CA 簽署。')
            else:
                path = filedialog.askopenfilename(parent=self.root,
                    title='選擇 PDF（也可先在主視窗開啟）',
                    filetypes=[('PDF 文件', '*.pdf')])
            if not path:
                return
            from audit_evidence import windows_logon_identity
            from certificate_gateway import WindowsCertificateBackend
            from signoff_v2 import verify_evidence_pdf as verify_v2, has_v2_evidence
            from adobe_signature import count_adobe_signatures, inspect_adobe_signature
            identity = windows_logon_identity()
            ca = WindowsCertificateBackend()
            result = ca.eligibility()
            if result['status'] != 'ready':
                raise RuntimeError('此功能必須有符合目前 Windows 身分的 CA 文件簽署憑證。' + result.get('message', ''))
            checked = verify_v2(path, ca_backend=ca) if has_v2_evidence(path) else None
            if checked is not None and not checked['valid']:
                raise ValueError('多人簽署證據有異常，停止 Adobe 簽署：' + checked['message'])
            existing = count_adobe_signatures(path)
            if existing:
                check_native = inspect_adobe_signature(path, ca_backend=ca)
                if not check_native['valid']:
                    raise ValueError('既有 Adobe 簽章驗證失敗，不允許追加：' + check_native['message'])
            purpose = simpledialog.askstring('Adobe 數位簽章意圖',
                '輸入本次簽署意圖。每位簽署者會在 Adobe 簽名面板保留獨立的 CA 簽章。',
                initialvalue='已審閱並同意', parent=self.root)
            if not purpose:
                return
            confirmed = messagebox.askyesno('Adobe CA 數位簽章確認',
                f'檔案：{os.path.basename(path)}\n'
                f'Windows 帳號：{identity["account"]}\n'
                f'既有隱藏證據：{len(checked["events"]) if checked else 0} 筆\n'
                f'既有 Adobe 數位簽章：{existing} 筆\n'
                f'本次意圖：{purpose}\n\n'
                '將以增量方式新增一筆 Adobe 可辨識的個人 CA 數位簽章。\n'
                '所有先前的 Adobe 簽章都會逐一驗證，不重建已簽頁面。\n'
                '已有的 AD 內嵌紀錄不會冒稱為 CA 數位簽章。\n\n'
                '確認以目前使用者的個人 CA 私鑰簽署？', parent=self.root)
            if not confirmed:
                return
            folder = (self.output_dir.get().strip() or os.path.dirname(path))
            base = os.path.splitext(os.path.basename(path))[0]
            out = os.path.join(folder, base + '_DigitalSigned.pdf')
            for suffix in range(2, 1000):
                if not os.path.exists(out):
                    break
                out = os.path.join(folder, f'{base}_DigitalSigned_{suffix}.pdf')
            if os.path.exists(out):
                raise RuntimeError('無法取得未使用的數位簽章輸出檔名')
            from signing_gateway import sign_pdf_with_windows_certificate
            signed = sign_pdf_with_windows_certificate(path, out, identity, purpose)
            out = signed['path']
            if not inspect_adobe_signature(out, ca_backend=ca)['valid']:
                raise RuntimeError('輸出的 Adobe 數位簽章驗證未通過，不能作為最終簽署附件')
            # If final sealing was performed on this mail's visible-signed
            # output or intermediate evidence, associate the verified PDF with
            # that same source revision for a later Outlook reply.
            if self.outlook_session:
                for source in self.outlook_session[2]:
                    if source not in self.files:
                        continue
                    prior = self.confirmed_outputs.get(source)
                    source_versions = [self.last_saved.get(source),
                                       prior[0] if prior else None]
                    if os.path.normcase(os.path.abspath(path)) in {
                            os.path.normcase(os.path.abspath(p)) for p in source_versions if p}:
                        self.confirmed_outputs[source] = (out, self._signoff_revision(source))
                        break
            # The newly signed output is a new tab; never overwrite the source.
            if not self.add_file(out):
                raise RuntimeError('已簽 PDF 產生且通過驗章，但無法在主視窗重新開啟：' + out)
            self.status.config(text='CA 數位簽章完成；已切換到新簽章 PDF 分頁。')
            messagebox.showinfo('Adobe 數位簽章已產生',
                f'輸出檔案：{out}\n\n'
                f'簽署者憑證：{signed["certificate"].get("subject", "") }\n'
                f'簽發者：{signed["certificate"].get("issuer", "") }\n'
                '簽章引擎：pyHanko + Windows CNG/CryptoAPI\n\n'
                '請使用 Adobe Acrobat Reader 的「簽名」面板逐一查看。\n'
                '若顯示不受信任，請由 IT 確認 Adobe 對公司 CA 的信任設定。\n'
                '先前多人內嵌證據仍由 PDFQuickSign 查驗。', parent=self.root)
        except Exception as exc:
            logging.exception('Adobe CA final seal failed')
            messagebox.showerror('Adobe 數位簽章失敗', str(exc), parent=self.root)

    def manage_personal_certificates(self):
        """Open Windows' built-in Current User certificate manager."""
        inspection_error = None
        try:
            from certificate_gateway import WindowsCertificateBackend
            records = WindowsCertificateBackend().list_certificates()
            if records:
                lines = []
                for item in records:
                    lines.append(
                        f"{item.get('subject', '未知主體')}\n"
                        f"  簽發者：{item.get('issuer', '未知')}\n"
                        f"  有效至：{item.get('expires_utc', '未知')}\n"
                        f"  私鑰：{item.get('has_private_key', 'False')}｜"
                        f"身分：{item.get('identity_match', 'False')}｜"
                        f"用途：{item.get('purpose_ok', 'False')}｜"
                        f"狀態：{item.get('status', 'not_eligible')}"
                    )
                messagebox.showinfo('Windows 個人憑證狀態', '\n\n'.join(lines[:20]), parent=self.root)
            else:
                messagebox.showinfo('Windows 個人憑證狀態',
                    'CurrentUser\\My 目前沒有可列出的個人憑證。', parent=self.root)
        except Exception as exc:
            inspection_error = str(exc)
            logging.exception('Certificate inventory failed before opening certmgr')
        try:
            system_root = os.environ.get('SystemRoot', r'C:\Windows')
            mmc = os.path.join(system_root, 'System32', 'mmc.exe')
            if not os.path.isfile(mmc):
                raise FileNotFoundError('Windows MMC 不存在：' + mmc)
            subprocess.Popen([mmc, 'certmgr.msc'], close_fds=True)
            if inspection_error:
                messagebox.showwarning('憑證檢查未完成',
                    '已開啟 Windows 憑證管理器，但 PDFQuickSign 無法先行列出憑證：\n\n'
                    + inspection_error, parent=self.root)
        except Exception as exc:
            logging.exception('Windows certificate manager failed to open')
            detail = str(exc)
            if inspection_error:
                detail = '憑證檢查：' + inspection_error + '\n\n開啟管理器：' + detail
            messagebox.showerror('無法開啟憑證管理', detail, parent=self.root)

    def request_personal_certificate(self):
        """Enroll only through the approved AD CS template and Windows identity."""
        try:
            from certificate_gateway import WindowsCertificateBackend
            backend = WindowsCertificateBackend()
            before = backend.eligibility()
            if before.get('status') == 'ready':
                messagebox.showinfo('個人憑證已可使用',
                    '已找到符合目前 Windows 身分的個人文件簽署憑證。\n\n'
                    + before.get('certificate', {}).get('subject', ''), parent=self.root)
                return
            result = backend.enroll_current_user()
            if result['status'] == 'needs_template':
                messagebox.showwarning('需要 IT 設定 AD CS 範本', result['message'] +
                    '\n\n請由 IT 將核准的「文件簽署」範本名稱設定為\nPDFQUICKSIGN_ADCS_TEMPLATE，'
                    '並授與目前使用者 Enroll 權限。', parent=self.root)
            elif result['status'] == 'ready':
                cert = result.get('certificate') or {}
                messagebox.showinfo('憑證申請完成', result['message'] + '\n\n' +
                    cert.get('subject', '') + '\n有效至：' + cert.get('expires_utc', ''), parent=self.root)
            else:
                messagebox.showerror('憑證申請未完成', result.get('message', '未知錯誤'), parent=self.root)
        except Exception as exc:
            logging.exception('AD CS enrollment failed')
            messagebox.showerror('憑證申請失敗', str(exc), parent=self.root)

    def merge_parallel_signoffs(self):
        """Bundle independently signed parallel branches without forging native /Sig."""
        paths = filedialog.askopenfilenames(parent=self.root,
            title='選擇同一份原稿的多人回傳 PDF（至少兩份）',
            filetypes=[('PDF 文件', '*.pdf')])
        if not paths:
            return
        try:
            from parallel_merge import merge_parallel, inspect_parallel
            from certificate_gateway import WindowsCertificateBackend
            ca = WindowsCertificateBackend()
            folder = self.output_dir.get().strip() or os.path.dirname(paths[0])
            if not messagebox.askyesno('確認合併平行會簽',
                    f'已選擇 {len(paths)} 份回傳 PDF。\n\n'
                    '將逐份檢查原稿 SHA-256、簽署者、證據及 CA 數位簽章。\n'
                    '原稿版本不一致、重複簽署者或簽章異常將直接停止。\n\n'
                    '合併 PDF 不會偽造 Adobe 多人簽章：原始分支將以附件保留，\n'
                    '在 Adobe 開啟各附件即可逐一查看各人的原始數位簽章。\n'
                    '主文件頁面仍為共同原稿；各分支的可見簽名保留在附件中。\n\n'
                    '是否繼續？', parent=self.root):
                return
            merged = merge_parallel(paths, folder, ca_backend=ca)
            result_path = merged
            seal = ca.eligibility()
            if seal['status'] == 'ready':
                if messagebox.askyesno('以公司 CA 封存合併結果（建議）',
                        '已找到可用的個人 CA 憑證。\n\n'
                        '是否由目前登入者對合併檔做最終 Adobe 數位簽章？\n'
                        '簽署後會保護整份合併清單與內嵌回傳附件。\n'
                        '這不會把各分支的簽章改列成主文件的多人簽章。',
                        parent=self.root):
                    from audit_evidence import windows_logon_identity
                    from adobe_signature import seal_for_adobe
                    identity = windows_logon_identity()
                    result_path = seal_for_adobe(merged, folder, identity,
                                                 '平行 ISO 文件會簽合併封存', ca_backend=ca)
                    # Keep only the signed result, not a competing unsealed copy.
                    checked_seal = inspect_parallel(result_path, ca_backend=ca)
                    if not checked_seal['valid'] or not checked_seal['container_ca_sealed']:
                        raise ValueError('封存後平行會簽簽章驗證未通過')
                    os.unlink(merged)
            checked = inspect_parallel(result_path, ca_backend=ca)
            if not checked['valid']:
                raise ValueError('合併完成但驗證失敗：' + checked['message'])
            self.status.config(text=f'已合併 {checked["branch_count"]} 份平行會簽結果')
            messagebox.showinfo('平行會簽合併成功',
                f'輸出：{result_path}\n\n'
                f'會簽分支：{checked["branch_count"]} 份\n'
                f'原始分支 CA 證據：{("皆有" if checked["all_branches_ca"] else "部分只有 AD 紀錄")}\n'
                f'合併者 Adobe 封存：{("有" if checked["container_ca_sealed"] else "無（尚未受憑證保護）")}\n\n'
                '在 Adobe Reader 附件面板分別開啟各分支 PDF，查驗每位簽署者。\n'
                '使用 PDFQuickSign「驗證／匯出 PDF 稽核證據」可一次檢查全部。',
                parent=self.root)
        except Exception as exc:
            logging.exception('Parallel signoff merge failed')
            messagebox.showerror('平行會簽合併失敗', str(exc), parent=self.root)

    def inspect_audit_evidence(self):
        path = filedialog.askopenfilename(parent=self.root,
                   title='選擇要驗證的 PDF', filetypes=[('PDF 文件', '*.pdf')])
        if not path:
            return
        try:
            from parallel_merge import is_parallel, inspect_parallel, export_parallel_report
            if is_parallel(path):
                from certificate_gateway import WindowsCertificateBackend
                report = inspect_parallel(path, ca_backend=WindowsCertificateBackend())
                names = '\n'.join(
                    f"  {i}. {e['account']}｜{e['action']}｜{e['assurance']}"
                    for i, e in enumerate(report['branches'], 1))
                text = (f"會簽合併檢查：{'通過' if report['valid'] else '失敗'}\n"
                        f"原始分支：{report['branch_count']} 份\n"
                        f"原始分支皆有 CA：{'是' if report['all_branches_ca'] else '否'}\n"
                        f"合併者 CA 封存：{'是' if report['container_ca_sealed'] else '否'}\n"
                        + names + '\n\n'
                        + ('錯誤：' + '; '.join(report['errors']) + '\n\n' if report['errors'] else '')
                        + '每位簽署者的 Adobe /Sig 在各自內嵌 PDF 附件中，'
                          '不是主文件上的多筆 /Sig。\n是否匯出 JSON 完整稽核報告？')
                if messagebox.askyesno('平行會簽驗證', text, parent=self.root):
                    dest = filedialog.asksaveasfilename(parent=self.root,
                        title='匯出平行會簽稽核報告', defaultextension='.json',
                        initialfile=os.path.splitext(os.path.basename(path))[0] + '_parallel_audit.json',
                        filetypes=[('JSON 稽核證據', '*.json')])
                    if dest:
                        export_parallel_report(path, dest, ca_backend=WindowsCertificateBackend())
                        messagebox.showinfo('稽核證據已匯出', dest, parent=self.root)
                return
            from signoff_v2 import has_v2_evidence
            from adobe_signature import count_adobe_signatures, inspect_adobe_signature
            from certificate_gateway import WindowsCertificateBackend
            native_count = count_adobe_signatures(path)
            native = inspect_adobe_signature(path, ca_backend=WindowsCertificateBackend()) if native_count else None
            if has_v2_evidence(path):
                from signoff_v2 import verify_evidence_pdf, export_evidence_report
                checked = verify_evidence_pdf(path)
                lines = []
                for event in checked['events']:
                    status = '通過' if event['valid'] else '失敗'
                    lines.append(f"{event['sequence']}. {event['account']}｜{event['action']}｜"
                                 f"{event['trust_label']}｜{status}\n"
                                 + ('   ' + '; '.join(event['errors']) + '\n' if event['errors'] else ''))
                native_lines = ''
                if native is not None:
                    native_lines = (f'\nAdobe CA 標準簽章：{native_count} 筆｜'
                                    + ('全部驗證通過' if native['valid'] else '驗證失敗')
                                    + '\n' + '\n'.join(
                                      f"  {x['sequence']}. {x['name']}｜{x['reason']}"
                                      for x in native.get('signatures', [])) + '\n')
                    if not native['valid']:
                        native_lines += '錯誤：' + native['message'] + '\n'
                message = (f"整體驗證：{'通過' if checked['valid'] and (native is None or native['valid']) else '失敗'}\n"
                           f"原稿指紋：{'一致' if checked['base_original_valid'] else '不一致'}\n"
                           f"最新頁面：{'一致' if checked['current_visible_content_valid'] else '遭變更'}\n\n"
                           + '\n'.join(lines) + '\n' + native_lines
                           + 'AD 工作階段紀錄不是 CA 簽章；內嵌 CMS 與 Adobe /Sig 分開驗證。\n'
                           '工作站簽署時間非第三方可信時間戳。\n\n'
                           '是否匯出 JSON 完整稽核報告？')
            elif native is not None:
                report = {'valid': native['valid'], 'type': 'adobe_native_ca',
                          'count': native['count'], 'signatures': native.get('signatures', []),
                          'message': native['message']}
                message = (f"Adobe 數位簽章：{native_count} 筆｜"
                           + ('全部驗證通過' if native['valid'] else '驗證失敗')
                           + '\n' + '\n'.join(f"{x['sequence']}. {x['name']}｜{x['reason']}" for x in native.get('signatures', []))
                           + '\n\n是否匯出 JSON 稽核結果？')
                def export_evidence_report(source, destination):
                    with open(destination, 'w', encoding='utf-8') as f:
                        json.dump(report, f, ensure_ascii=False, indent=2)
            else:
                from audit_evidence import verify_evidence_pdf, export_evidence_report
                checked = verify_evidence_pdf(path)
                record = checked['record']
                identity = record.get('windows_identity') or {}
                message = ('舊版單次 AD 稽核紀錄：' + ('一致' if checked['valid'] else '不一致')
                           + '\nWindows 帳號：' + str(identity.get('account', '未知'))
                           + '\n時間：' + str(record.get('confirmed_at_utc', '未知'))
                           + '\n這不是 CA 數位簽章，不能直接追加 v2 多人簽署。\n\n'
                           + '是否匯出 JSON 稽核報告？')
            if not messagebox.askyesno('PDF 稽核驗證', message, parent=self.root):
                return
            dest = filedialog.asksaveasfilename(parent=self.root,
                title='匯出稽核證據報告', defaultextension='.json',
                initialfile=os.path.splitext(os.path.basename(path))[0] + '_audit.json',
                filetypes=[('JSON 稽核證據', '*.json')])
            if dest:
                export_evidence_report(path, dest)
                messagebox.showinfo('證據已匯出', dest, parent=self.root)
        except Exception as exc:
            messagebox.showerror('無法驗證稽核證據', str(exc), parent=self.root)

    def _save_edited_interactive(self, path):
        """Save an unsigned edit to a chosen path, backing up confirmed overwrites."""
        item = self.files[path]
        origin = os.path.abspath(item.get('origin_path') or path)
        target = filedialog.asksaveasfilename(parent=self.root, title='儲存編輯後的 PDF',
            initialdir=os.path.dirname(origin), initialfile=item.get('suggested_save_name', os.path.basename(origin)),
            defaultextension='.pdf', filetypes=[('PDF 文件','*.pdf')], confirmoverwrite=False)
        if not target: return False
        target = os.path.abspath(target)
        target_key = os.path.normcase(target)
        for other, value in self.files.items():
            if other != path and os.path.normcase(os.path.abspath(value.get('origin_path') or other)) == target_key:
                messagebox.showwarning('無法儲存', '目標文件正在另一個分頁開啟，請先關閉該分頁。', parent=self.root)
                return False
        exists = os.path.exists(target)
        if exists:
            if not messagebox.askyesno('確認覆寫', '要覆寫這個 PDF 嗎？\n程式會先在同一資料夾保留備份：\n'+target, parent=self.root):
                return False
            from pdf_editor_core import assert_unsigned
            assert_unsigned(target)
        data = item['doc'].tobytes(garbage=3, deflate=True)
        folder = os.path.dirname(target)
        os.makedirs(folder, exist_ok=True)
        fd, temp_path = tempfile.mkstemp(prefix='.PDFQuickSign_Edit_', suffix='.pdf', dir=folder)
        reserved = False
        closed = False
        backup = None
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if exists:
                backup_base = target + '.before-edit-' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
                for number in range(1000):
                    backup = backup_base + ('' if number == 0 else f'-{number}') + '.bak'
                    try:
                        backup_fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                        break
                    except FileExistsError:
                        continue
                else: raise RuntimeError('無法建立不重複的備份檔名')
                try:
                    with open(target, 'rb') as src, os.fdopen(backup_fd, 'wb') as out:
                        shutil.copyfileobj(src, out)
                except Exception:
                    try: os.unlink(backup)
                    except OSError: pass
                    raise
            else:
                target_fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(target_fd)
                reserved = True
            if os.path.normcase(os.path.abspath(path)) == target_key:
                item['doc'].close()
                closed = True
            os.replace(temp_path, target)
            temp_path = None
            reserved = False
        except Exception:
            if reserved:
                try: os.unlink(target)
                except OSError: pass
            raise
        finally:
            if closed: item['doc'] = _pdf_engine().open(target)
            if temp_path:
                try: os.unlink(temp_path)
                except OSError: pass
        item['saved'] = True
        item['rotation_dirty'] = False
        item['origin_path'] = target
        self.last_saved[path] = target
        self._autosave_pending.discard(path)
        self.status.config(text='已儲存：'+target + ('；備份：'+backup if backup else ''))
        self._schedule_plugin_document_notice()
        return True

    def _save_interactive(self, path):
        try:
            item = self.files[path]
            if not any(item['positions'].values()) and (item.get('unsigned_edit_document') or item.get('rotation_dirty')):
                return self._save_edited_interactive(path)
            error = self.save_one(path)
            if error:
                messagebox.showwarning('未儲存', error, parent=self.root)
                return False
            self.status.config(text='已儲存簽名副本（非憑證數位簽章）：'+self.last_saved.get(path,''))
            return True
        except Exception as exc:
            logging.exception('Interactive save failed')
            messagebox.showerror('儲存失敗', str(exc), parent=self.root)
            return False

    def _confirm_save_document(self, path):
        item = self.files[path]
        if item['saved'] or not (any(item['positions'].values()) or item.get('rotation_dirty') or item.get('unsigned_edit_document')):
            return True
        choice = messagebox.askyesnocancel('尚未儲存',
            f"是否儲存 {item.get('display_name', os.path.basename(path))}？\n是：儲存；否：不儲存；取消：返回。", parent=self.root)
        if choice is None: return False
        return self._save_interactive(path) if choice else True

    def save_current(self):
        if self._pdf_editor is not None:
            return self._pdf_editor.save_edited()
        action = self._plugin_file_actions().get('save')
        if action:
            return action()
        selected = self.tabs.select()
        if not self.active or self.active not in self.files or str(self.files[self.active]['tab']) != selected:
            messagebox.showwarning('缺少資料', '請先選取要儲存的 PDF 文件分頁。', parent=self.root); return
        return self._save_interactive(self.active)

    def save_all(self):
        if not self.files:
            messagebox.showwarning('缺少資料', '請先加入 PDF'); return
        ok=0; failed=[]
        for p in list(self.files):
            try:
                if self._save_interactive(p): ok+=1
                else:
                    failed.append(f'{os.path.basename(p)}：未儲存或已取消')
                    break
            except Exception as exc: failed.append(f'{os.path.basename(p)}：{exc}')
        if failed:
            messagebox.showwarning('批次儲存結果',f'成功 {ok} 份；未完成 {len(failed)} 份\n'+'\n'.join(failed[:15]))
        else:
            self.status.config(text=f'已成功儲存 {ok} 份 PDF 到指定目錄，可繼續拖入下一份。')

    def close(self):
        providers = [state['service'] for state in
                     list(self._plugin_tabs.values()) + list(self._plugin_command_runs.values())
                     if state.get('service') and state['service'].has_service_calls()]
        if providers:
            if messagebox.askyesno('外掛服務尚在使用',
                    '外掛服務仍有背景工作。是否要求取消並等候工作結束？', parent=self.root):
                for service in providers: service.cancel_service_calls()
                self.status.config(text='已要求取消外掛服務工作；完成後才能關閉程式。')
            return
        if self._pdf_editor is not None:
            editor = self._pdf_editor
            if not editor.close(): return
            if getattr(editor, '_close_requested_save', False) and not self._save_interactive(self.active): return
        for state in list(self._plugin_tabs.values()):
            try:
                can_close = getattr(state['instance'], 'can_close', None)
                if callable(can_close) and not can_close(): return
            except Exception:
                logging.exception('Plugin close check failed: %s', state['id'])
                messagebox.showerror('外掛關閉失敗', '外掛無法確認是否可以關閉，請查看診斷紀錄。', parent=self.root)
                return
        if self._workspace_busy and not messagebox.askyesno(
                '後端工作尚未完成',
                '翻譯或 Mermaid API 仍在執行，現在關閉將放棄這次結果。仍要關閉？', parent=self.root):
            return
        plugin_jobs = self._plugin_command_runs or any(
            state.get('service') and state['service']._jobs for state in self._plugin_tabs.values())
        if plugin_jobs and not messagebox.askyesno(
                '外掛工作尚未完成', '關閉程式將要求取消外掛背景工作，仍要關閉嗎？', parent=self.root):
            return
        if any(var.get() for var in self._plugin_secret_entries.values()):
            if not messagebox.askyesno('機密尚未儲存', '輸入的機密尚未儲存，關閉程式會放棄輸入。仍要關閉嗎？', parent=self.root):
                return
        if self._plugin_settings_drafts:
            choice = messagebox.askyesnocancel('外掛設定尚未儲存',
                '是否儲存外掛設定？\n是：儲存；否：放棄；取消：返回。', parent=self.root)
            if choice is None: return
            if choice:
                for plugin_id in list(self._plugin_settings_drafts):
                    if not self._save_plugin_settings_draft(plugin_id): return
        # Flush any completed but still queued signature changes before exit.
        self.dragging = None
        for path, item in list(self.files.items()):
            if any(item['positions'].values()) and not item['saved']:
                self._autosave_pending.add(path)
        self._flush_autosave()
        still_dirty = [p for p, item in self.files.items()
                       if (any(item['positions'].values()) or item.get('rotation_dirty')
                           or item.get('unsigned_edit_document')) and not item['saved']]
        for path in still_dirty:
            if not self._confirm_save_document(path): return
        if self._save_timer is not None:
            try: self.root.after_cancel(self._save_timer)
            except tk.TclError: pass
            self._save_timer = None
        if self._autosave_timer is not None:
            try: self.root.after_cancel(self._autosave_timer)
            except tk.TclError: pass
            self._autosave_timer = None
        self.save_settings()
        for state in list(getattr(self, '_ribbon_plugin_instances', {}).values()):
            try:
                close_fn = getattr(state['instance'], 'close', None)
                if callable(close_fn):
                    close_fn()
            except Exception:
                logging.exception('Ribbon plugin cleanup failed: %s', state['id'])
            state['service'].close()
            if state['frame'].winfo_exists():
                state['frame'].destroy()
        self._ribbon_plugin_instances.clear()
        for tab in list(self._plugin_tabs):
            if not self._close_plugin(tab, check=False): return
        for plugin_id in list(self._plugin_command_runs):
            self._finish_plugin_command(plugin_id)
        for f in self.files.values(): f['doc'].close()
        if self._document_workspace is not None and not self._workspace_busy:
            self._document_workspace.close()
            self._document_workspace = None
        self.root.destroy()
        self.attachment_cache.cleanup()
        self.editor_cache.cleanup()

def _parse_startup_args(argv=None):
    import argparse
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--outlook-job', default=None)
    parser.add_argument('--plugin-command', default=None)
    parser.add_argument('--plugin-job', default=None)
    parser.add_argument('--no-plugins', action='store_true',
                        help='啟動時不掃描、不載入外掛')
    return parser.parse_known_args(argv)


def main():
    startup_clock = time.perf_counter()
    args, unknown = _parse_startup_args()
    if unknown:
        logging.warning('Ignored unsupported CLI args: %s', unknown)
    dnd_available = TkinterDnD is not None
    if DND_IMPORT_ERROR is not None:
        logging.error('TkinterDnD import error: %r', DND_IMPORT_ERROR)
    if dnd_available:
        try:
            root = TkinterDnD.Tk()
        except Exception:
            logging.exception('TkinterDnD root initialization failed; using standard Tk')
            dnd_available = False
            root = tk.Tk()
    else:
        root = tk.Tk()
    def on_callback_exception(exc_type, value, tb):
        import traceback
        detail = ''.join(traceback.format_exception(exc_type, value, tb))
        logging.error('Unexpected Tk callback failure:\n%s', detail)
        try:
            messagebox.showerror('程式發生錯誤',
                                 '執行操作時發生錯誤，詳細內容已寫入啟動診斷檔。\n\n'
                                 + str(value), parent=root)
        except Exception:
            print(detail)

    root.report_callback_exception = on_callback_exception
    app = QuickSign(root, dnd_available=dnd_available,
                    load_plugins=not args.no_plugins)
    logging.info('Startup: GUI built in %.3f seconds (since quick_sign.main)', time.perf_counter() - startup_clock)
    root.after_idle(lambda: logging.info('Startup: first UI idle in %.3f seconds', time.perf_counter() - startup_clock))
    if args.plugin_command and args.no_plugins:
        logging.warning('Ignored --plugin-command because --no-plugins is active')
    elif args.plugin_command:
        try:
            plugin_id, command_id = args.plugin_command.split(':', 1)
        except ValueError:
            logging.error('Invalid external plugin command: %r', args.plugin_command)
        else:
            root.after(100, lambda pid=plugin_id, cid=command_id:
                       app._invoke_plugin_command(pid, cid))
    elif args.outlook_job and has_feature('outlook'):
        root.after(80, lambda: app.open_outlook_job(args.outlook_job))
    elif has_feature('outlook'):
        root.after(900, app.offer_outlook_integration_once)
    logging.info('PDF Quick Sign GUI created; DnD available: %s', app.dnd_available)
    root.mainloop()
    logging.info('PDF Quick Sign GUI closed')
    return app


if __name__ == '__main__':
    try:
        main()
    except Exception:
        logging.exception('PDF Quick Sign startup failure')
        raise
