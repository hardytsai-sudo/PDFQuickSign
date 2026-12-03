"""On-demand PDF editor window. Imported only when the user clicks 編輯.

Never marks an edited copy as digitally signed. The existing main-window
DocumentSigning workflow remains the sole route for actual CA signing.
"""
from __future__ import annotations

import datetime
import logging
import math
import os
import tempfile
import uuid
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog, colorchooser
from tkinter import font as tkfont

from pdf_editor_core import PdfEditSession
from pdf_editor_advanced import AdvancedPdfTools
from window_placement import center_child_window
from pdfquick_icons import draw_icon, bind_tooltip
from fluent_icons import fluent_icon
from theme_icons import load_theme_icon
from PIL import ImageTk


BG = '#1D2D43'
BAR = '#2B415F'
TEXT = '#F5F8FF'
ACCENT = '#85BBF6'


class PdfEditorWindow:
    def __init__(self, parent, source, on_saved=None, work_dir=None, embedded_host=None,
                 on_exit=None, embedded_toolbar_host=None, shared_canvas=None,
                 on_shared_page=None,page_transfer_callback=None,save_callback=None,ocr_callback=None,
                 plugin_context_callback=None, initial_page=0,
                 initial_fit=True, initial_scale=1.0, theme_palette=None):
        palette = theme_palette or {}
        self._bg_color = palette.get('shell', BG)
        self._bar_color = palette.get('panel', BAR)
        self._text_color = palette.get('text', TEXT)
        self._subtle_color = palette.get('subtle', '#D7E6F5')
        self._hover_color = palette.get('badge_bg', '#4774AA')
        self._active_bg = palette.get('accent', '#396A9B')
        self._edge_color = palette.get('edge', '#8AA5C4')
        self._btn_bg = palette.get('icon_surface', self._bar_color)
        self._btn_fg = palette.get('icon_fg', self._text_color)
        self._btn_hover = palette.get('icon_hover', self._hover_color)
        self._btn_edge = palette.get('button_edge', self._edge_color)
        self._canvas_bg = palette.get('canvas', '#64758b')
        self.session = PdfEditSession(source)
        self.advanced = AdvancedPdfTools(self.session)
        self.current_color = '#000000'
        self.text_color_explicit = False
        self.highlight_color = '#FFE26A'
        self.text_bold = False
        self.text_italic = False
        self.text_align = 'left'
        self._format_changed = False
        self._search_matches = []
        self.parent = parent
        self.shared_canvas = shared_canvas
        self._shared_page_callback = on_shared_page
        self.embedded = embedded_host is not None or shared_canvas is not None
        self._toolbar_host = embedded_toolbar_host
        self._shared_canvas_previous = {}
        self._shared_canvas_color = None
        self._on_exit = on_exit
        self._page_transfer_callback=page_transfer_callback
        self._save_callback=save_callback
        self._ocr_callback=ocr_callback
        self._plugin_context_callback=plugin_context_callback
        self._shortcuts_previous = {}
        self.on_saved = on_saved
        self.work_dir = os.path.abspath(work_dir) if work_dir else None
        # Shared mode borrows the *actual* signing canvas and parent Form.
        # Do not create or pack a second PDF viewport.
        self.win = (parent if shared_canvas is not None else
                    (tk.Frame(embedded_host, bg=self._bg_color) if self.embedded else tk.Toplevel(parent)))
        sw, sh = parent.winfo_screenwidth(), parent.winfo_screenheight()
        if self.embedded:
            if shared_canvas is None:
                self.win.pack(fill='both',expand=True)
        else:
            self.win.title('PDF 編輯｜' + os.path.basename(source) + '（編輯稿非數位簽章）')
            center_child_window(self.win,parent,min(1120, max(700, sw-70)),min(780, max(500, sh-110)))
            self.win.minsize(min(800, sw), min(520, sh))
            self.win.protocol('WM_DELETE_WINDOW',self.close)
        if shared_canvas is None:
            self.win.configure(bg=self._bg_color)
        candidates = ('Microsoft JhengHei UI','Microsoft JhengHei',
                      'Noto Sans CJK TC','Noto Sans TC','Segoe UI','Arial')
        available = {f.casefold(): f for f in tkfont.families(self.win)}
        self.font_family = next((available[f.casefold()] for f in candidates
                                 if f.casefold() in available),
                                tkfont.nametofont('TkDefaultFont',root=self.win).actual('family'))
        # Initialize directly on the page/view already visible in the signing
        # workspace. This prevents a transient render of page 1 when the user
        # merely exposes the editing toolbar.
        self.page_index = max(0, min(int(initial_page), self.session.page_count - 1))
        self.scale = max(.2, min(2.5, float(initial_scale)))
        self.fit = bool(initial_fit)
        self.mode = 'select'
        self._objects = []
        self.selected = []
        self._gesture = None
        self._inline = None
        self._preview = None
        self._thumbnail = None
        self._list_drag_origin = None
        self._last_saved = None

        # Keep the save action visible while narrow / HiDPI screens can scroll
        # optional editing controls along the same single-row toolbar.
        # In embedded mode the editor replaces only the shared app toolbar.
        # The application title, document viewport and footer never disappear.
        commandbar_parent = embedded_toolbar_host if embedded_toolbar_host is not None else self.win
        commandbar_shell = tk.Frame(commandbar_parent, bg=self._bar_color)
        commandbar_shell.pack(fill='x')
        self._commandbar_shell = commandbar_shell
        # Primary row holds the scrollable tool strip + right-pinned finish actions.
        # Secondary context bar (formatbar) packs cleanly below this row inside
        # commandbar_shell so it NEVER overlaps the PDF canvas or gets clipped.
        primary_row = tk.Frame(commandbar_shell, bg=self._bar_color)
        primary_row.pack(fill='x')
        self._primary_toolbar_row = primary_row
        save_host = tk.Frame(primary_row, bg=self._bar_color)
        save_host.pack(side='right', padx=(2, 5))
        nav = tk.Frame(primary_row, bg=self._bar_color)
        commandbar_canvas = tk.Canvas(primary_row, bg=self._bar_color, height=38,
                                      borderwidth=0, highlightthickness=0,
                                      xscrollincrement=45)
        commandbar_canvas.pack(side='left', fill='x', expand=True)
        commandbar = tk.Frame(commandbar_canvas, bg=self._bar_color)
        commandbar_canvas.create_window((0, 0), window=commandbar, anchor='nw')
        self._editor_icons = []
        self._editor_tooltips = []
        self._responsive_buttons = []
        self._responsive_density = None
        for icon_name, direction, tip in (
            ('scroll-left', -4, '向左查看更多工具'),
            ('scroll-right', 4, '向右查看更多工具')):
            photo = ImageTk.PhotoImage(draw_icon(icon_name, 18), master=self.win)
            self._editor_icons.append(photo)
            btn = tk.Button(nav, image=photo, bg=self._bar_color, relief='flat', borderwidth=0,
                 activebackground=self._hover_color, cursor='hand2',
                 command=lambda d=direction: commandbar_canvas.xview_scroll(d,'units'))
            btn.pack(side='left', padx=1)
            self._editor_tooltips.append(bind_tooltip(btn, tip))
        def apply_responsive_density(avail_width):
            if avail_width <= 1:
                return
            if avail_width >= 1260:
                density = 'wide'
                btn_padx, btn_pady, font_sz, show_secondary_text = 7, 3, 10, True
            elif avail_width >= 980:
                density = 'medium'
                btn_padx, btn_pady, font_sz, show_secondary_text = 5, 2, 9, True
            else:
                density = 'compact'
                btn_padx, btn_pady, font_sz, show_secondary_text = 3, 2, 9, False
            if density == self._responsive_density:
                return
            self._responsive_density = density
            for btn, meta in list(self._responsive_buttons):
                try:
                    if not btn.winfo_exists():
                        continue
                    weight = 'bold' if meta.get('prominent') else 'normal'
                    cfg = dict(padx=btn_padx, pady=btn_pady,
                               font=(self.font_family, font_sz, weight))
                    if meta.get('has_icon') and meta.get('collapsible_text'):
                        cfg['text'] = meta['caption'] if show_secondary_text else ''
                    btn.configure(**cfg)
                except tk.TclError:
                    pass
            for grp_btn in getattr(self, '_editor_group_buttons', {}).values():
                try:
                    if grp_btn.winfo_exists():
                        grp_btn.configure(padx=max(4, btn_padx), pady=btn_pady,
                                          font=(self.font_family, font_sz))
                except tk.TclError:
                    pass
        def size_toolbar(event=None):
            if not commandbar.winfo_exists(): return
            shell_w = commandbar_shell.winfo_width()
            if shell_w > 1:
                apply_responsive_density(shell_w)
            commandbar.update_idletasks()
            width = commandbar.winfo_reqwidth() + 10
            fixed_h = 40
            commandbar_canvas.configure(height=fixed_h, scrollregion=(0, 0, width, fixed_h))
            avail = max(1, commandbar_canvas.winfo_width())
            if width > avail + 2 and not nav.winfo_manager():
                nav.pack(side='right', before=commandbar_canvas)
            elif width <= avail + 2 and nav.winfo_manager():
                nav.pack_forget()
                commandbar_canvas.xview_moveto(0)
        commandbar.bind('<Configure>', size_toolbar, add='+')
        commandbar_canvas.bind('<Configure>', size_toolbar, add='+')
        commandbar_shell.bind('<Configure>', size_toolbar, add='+')
        commandbar_canvas.bind('<MouseWheel>',
            lambda e: commandbar_canvas.xview_scroll(-1 if e.delta > 0 else 1, 'units'))
        self._editor_commandbar = commandbar
        self._editor_toolbar_canvas = commandbar_canvas
        self._editor_toolbar_resizer = size_toolbar
        self._editor_groups = {}
        self._editor_group_buttons = {}
        self._active_editor_group = None
        def toggle_editor_group(name):
            selected = None if self._active_editor_group == name else name
            for key, frame in self._editor_groups.items():
                frame.pack_forget()
                is_sel = key == selected
                self._editor_group_buttons[key].configure(
                    bg=self._active_bg if is_sel else self._btn_bg,
                    fg='#FFFFFF' if is_sel else self._btn_fg)
            if selected:
                self._editor_groups[selected].pack(side='left')
            self._active_editor_group = selected
            size_toolbar()
        self._tool_btn(commandbar, '↶', self.undo, '復原 Ctrl+Z')
        self._tool_btn(commandbar, '↷', self.redo, '重做 Ctrl+Y')
        self._tool_btn(commandbar, '◀', lambda: self.step_page(-1), '上一頁（Page Up）')
        self._editor_page_var = tk.StringVar(value='1 / 1')
        tk.Label(commandbar, textvariable=self._editor_page_var, bg=self._bar_color,
                 fg=self._text_color, font=(self.font_family, 9, 'bold')).pack(side='left', padx=3)
        self._tool_btn(commandbar, '▶', lambda: self.step_page(1), '下一頁（Page Down）')
        self._mode_buttons = {}
        self._mode_buttons['select'] = self._tool_btn(commandbar, '選取', lambda:self.set_mode('select'),
                       '框選多個物件；拖曳移動、右下角縮放；Shift 加選')
        self._mode_buttons['text'] = self._tool_btn(commandbar, '文字', lambda:self.set_mode('text'),
                       '在頁面點選或拖曳建立文字編輯框；雙擊現有文字直接修改')
        self._mode_buttons['image'] = self._tool_btn(commandbar, '圖片', lambda:self.set_mode('image'),
                       '點選頁面插入圖片；插入後自動切回選取，可拖拉、縮放、右鍵刪除')
        for name in ('常用', '頁面', '檢視', '註記', '工具'):
            button = tk.Button(commandbar, text=name + ' ▾', bg=self._btn_bg, fg=self._btn_fg,
                activebackground=self._btn_hover, activeforeground=self._btn_fg, relief='flat', bd=0,
                highlightthickness=1, highlightbackground=self._btn_edge,
                padx=7, pady=3, cursor='hand2', font=(self.font_family, 10, 'bold'),
                command=lambda group=name: toggle_editor_group(group))
            button.pack(side='left', padx=2, pady=3)
            self._editor_group_buttons[name] = button
            self._editor_groups[name] = tk.Frame(commandbar, bg=self._bar_color)
        common = self._editor_groups['常用']
        pages = self._editor_groups['頁面']
        view = self._editor_groups['檢視']
        annotations = self._editor_groups['註記']
        tools = self._editor_groups['工具']
        self._tool_btn(common, '刪除選取', self.delete_selection,
                       '刪除所選文字／圖片，Ctrl+Z 可復原')
        self._toolbar_separator(common, '文字格式')
        tk.Label(common, text='字級', bg=self._bar_color, fg=self._text_color,
                 font=(self.font_family, 9)).pack(side='left', padx=(7, 1))
        self.font_size = tk.IntVar(value=12)
        self.font_spin = tk.Spinbox(common, from_=6, to=72, increment=1,
                     textvariable=self.font_size, width=3,
                     font=(self.font_family, 10), justify='center',command=self._commit_font_size)
        self.font_spin.pack(side='left', padx=(0, 6))
        self.font_size.trace_add('write', self._update_inline_font)
        self.font_spin.bind('<Return>', self._commit_font_size)
        self.font_spin.bind('<FocusOut>', self._commit_font_size)
        self._editor_tooltips.append(bind_tooltip(self.font_spin, '新增或雙擊編輯文字時使用此字體大小'))
        self._tool_btn(pages, '頁面工具', self.open_page_menu,
                       '頁面：插入、刪除、旋轉、排序、合併與分割')
        if self._page_transfer_callback is not None:
            self._tool_btn(pages,'跨文件頁面',self._page_transfer_callback,
                           '套用目前編輯後，拖曳複製或剪下頁面到另一份已開啟 PDF')
        self._tool_btn(view, '－', lambda:self.zoom(1/1.2), '縮小')
        self._tool_btn(view, '＋', lambda:self.zoom(1.2), '放大')
        self._tool_btn(view, '符合', self.zoom_fit, '符合視窗')
        self._tool_btn(annotations, '高亮', self.mark_highlight,
                       '選取一段或多段文字後高亮；未選取時點文字即可高亮')
        self._tool_btn(annotations, '註解', self.open_annotations_menu,
                       '底線、刪除線、便利貼、圖章、箭頭、線條與圖形')
        self._tool_btn(tools, '搜尋', self.search_text, '搜尋與取代')
        self._tool_btn(tools, '表單', self.open_forms_menu, '建立及填寫表單欄位')
        self._tool_btn(tools, '進階', self.open_advanced_menu, 'OCR、轉換、壓縮及加密')
        self._toolbar_separator(save_host, '完成')
        if self._save_callback is not None:
            self._tool_btn(save_host, '儲存編輯', self.save_edited, '套用編輯並選擇本機儲存位置')
        self._tool_btn(save_host, '關閉工具列', self.close,
                       '放棄尚未套用的修改並關閉編輯工具列')
        self._editor_save_button = self._tool_btn(save_host, '套用編輯', self.save_for_signing,
                   '套用未簽署編輯稿並回到簽署工具列；之後可選擇儲存或簽署', prominent=True)
        self.win.after_idle(size_toolbar)
        # Office-like context controls appear only for an active text selection.
        # Host inside commandbar_shell so it stacks cleanly as row 2 without overlapping canvas.
        # Permanently pack formatbar so selecting/deselecting text NEVER changes
        # toolbar height or makes the PDF canvas jump up and down.
        self.formatbar = tk.Frame(self._commandbar_shell, bg=self._bar_color,
                                  highlightthickness=1, highlightbackground=self._edge_color)
        self.formatbar.pack(fill='x', side='top', pady=(2, 0))
        self.format_hint = tk.Label(self.formatbar, text='文字格式', bg=self._bar_color, fg=self._text_color,
                             font=(self.font_family,9,'bold'))
        self.format_hint.pack(side='left', padx=5)
        self.format_font = ttk.Combobox(
            self.formatbar,
            values=['系統預設', '黑體 (Helvetica)', '襯線體 (Times)', '等寬字 (Courier)', '英文簽名'],
            state='readonly', width=14)
        self.format_font.current(0);self.format_font.pack(side='left', padx=2)
        self.format_font.bind('<<ComboboxSelected>>',self.change_font_profile)
        tk.Label(self.formatbar, text='字級', bg=self._bar_color, fg=self._text_color,
                 font=(self.font_family, 9)).pack(side='left', padx=(6, 1))
        self.format_font_spin = tk.Spinbox(
            self.formatbar, from_=6, to=72, increment=1,
            textvariable=self.font_size, width=3,
            font=(self.font_family, 10), justify='center',
            command=self._commit_font_size)
        self.format_font_spin.pack(side='left', padx=(0, 4))
        self.format_font_spin.bind('<Return>', self._commit_font_size)
        self.format_font_spin.bind('<FocusOut>', self._commit_font_size)
        self._editor_tooltips.append(bind_tooltip(self.format_font_spin, '直接調整選取文字或新增文字的字體大小'))
        self._format_color_btn = None
        for caption, icon_key, tip, handler in (
            ('B', None, '粗體', self.toggle_bold),
            ('I', None, '斜體', self.toggle_italic),
            ('', 'align-left', '靠左對齊', lambda: self.set_align('left')),
            ('', 'align-center', '置中對齊', lambda: self.set_align('center')),
            ('', 'align-right', '靠右對齊', lambda: self.set_align('right')),
            ('', 'text-color', '文字／標記顏色', self.pick_color),
            ('', 'highlight', '螢光高亮', self.mark_highlight),
            ('套用', 'apply-edit', '套用文字格式至選取文字', self.apply_selected_format),
        ):
            bprops = dict(command=handler, bg=self._bar_color, fg=self._text_color,
                          activebackground=self._hover_color, activeforeground=self._text_color,
                          relief='flat', bd=0, highlightthickness=0, cursor='hand2',
                          padx=6, pady=2, font=(self.font_family, 9, 'bold'))
            if icon_key:
                accent = self.current_color if icon_key == 'text-color' else None
                im = load_theme_icon(icon_key, 18, accent_color=accent)
                if im is not None:
                    ph = ImageTk.PhotoImage(im, master=self.win)
                    self._editor_icons.append(ph)
                    bprops['image'] = ph
                    if caption:
                        bprops.update(text=caption, compound='left')
                else:
                    bprops['text'] = caption or tip
            else:
                bprops['text'] = caption
            fbtn = tk.Button(self.formatbar, **bprops)
            fbtn.pack(side='left', padx=2, pady=3)
            self._editor_tooltips.append(bind_tooltip(fbtn, tip))
            if icon_key == 'text-color':
                self._format_color_btn = fbtn
        self.formatbar_visible=True

        if self.shared_canvas is not None:
            # Single physical PDF Canvas: notebook tabs, scrollbars and work area
            # are the SAME Tk widgets in both modes.  Only event bindings change.
            self._hidden_editor_controls = tk.Frame(self._commandbar_shell)
            self.pagelist = tk.Listbox(self._hidden_editor_controls)
            self.thumbnail_label = tk.Label(self._hidden_editor_controls)
            self.canvas = self.shared_canvas
            bindings = ('<Button-1>', '<B1-Motion>', '<Motion>',
                        '<ButtonRelease-1>', '<Double-Button-1>', '<Button-3>', '<Configure>',
                        '<Control-MouseWheel>', '<MouseWheel>', '<Button-4>',
                        '<Button-5>', '<Button-2>', '<B2-Motion>')
            self._shared_canvas_previous = {key: self.canvas.bind(key) for key in bindings}
            self._shared_canvas_color = self.canvas.cget('background')
            for key in bindings:
                self.canvas.unbind(key)
            self.canvas.configure(cursor='arrow')
            self.canvas.bind('<Button-1>', self.on_canvas_press)
            self.canvas.bind('<B1-Motion>', self.on_canvas_drag)
            self.canvas.bind('<ButtonRelease-1>', self.on_canvas_release)
            self.canvas.bind('<Double-Button-1>', self.on_canvas_double)
            self.canvas.bind('<Button-3>', self.on_canvas_context)
            self.canvas.bind('<Configure>', lambda event: self.render())
            self.canvas.bind('<Control-MouseWheel>',
                lambda event: self.zoom(1.2 if event.delta > 0 else 1/1.2))
            self.canvas.bind('<MouseWheel>', lambda event:
                self.canvas.yview_scroll(-1 if event.delta > 0 else 1, 'units'))
            self.canvas.bind('<Button-4>', lambda event:
                self.canvas.yview_scroll(-2, 'units'))
            self.canvas.bind('<Button-5>', lambda event:
                self.canvas.yview_scroll(2, 'units'))
            self.canvas.bind('<Button-2>', lambda event: self.canvas.scan_mark(event.x,event.y))
            self.canvas.bind('<B2-Motion>', lambda event:
                self.canvas.scan_dragto(event.x,event.y,gain=1))
        else:
            main = tk.PanedWindow(self.win, orient='horizontal', bg=BG, sashwidth=5, sashrelief='flat')
            main.pack(fill='both',expand=True,padx=5,pady=4)
            side = tk.Frame(main,bg=BAR,width=170)
            main.add(side,minsize=155)
            viewer = tk.Frame(main,bg=BG)
            main.add(viewer,minsize=400)
            tk.Label(side,text='頁面｜拖曳可排序',bg=BAR,fg=TEXT,
                     font=(self.font_family,10,'bold')).pack(fill='x',pady=7)
            self.thumbnail_label = tk.Label(side,bg=BAR)
            self.thumbnail_label.pack(pady=(0,6))
            listframe = tk.Frame(side,bg=BAR)
            listframe.pack(fill='both',expand=True,padx=8,pady=2)
            self.pagelist = tk.Listbox(listframe,selectmode='browse',activestyle='none',
                bg='#18283E',fg=TEXT,selectbackground='#396A9B',selectforeground=TEXT,
                highlightthickness=0,borderwidth=0,font=(self.font_family,10))
            sb=ttk.Scrollbar(listframe,command=self.pagelist.yview)
            self.pagelist.configure(yscrollcommand=sb.set)
            self.pagelist.pack(side='left',fill='both',expand=True)
            sb.pack(side='right',fill='y')
            self.pagelist.bind('<<ListboxSelect>>',self.on_page_select)
            self.pagelist.bind('<ButtonPress-1>',self.on_page_drag_start)
            self.pagelist.bind('<ButtonRelease-1>',self.on_page_drag_end)
            sideactions = tk.Frame(side,bg=BAR)
            sideactions.pack(fill='x',pady=6)
            for caption,callback in (('↑',lambda:self.move_page(-1)),('↓',lambda:self.move_page(1)),
                                     ('刪頁',self.delete_page),('旋轉',self.rotate_page)):
                self._tool_btn(sideactions,caption,callback,'頁面管理',padx=1)

            self.canvas=tk.Canvas(viewer,background='#64758b',highlightthickness=0)
            vert=ttk.Scrollbar(viewer,orient='vertical',command=self.canvas.yview)
            hori=ttk.Scrollbar(viewer,orient='horizontal',command=self.canvas.xview)
            self.canvas.configure(yscrollcommand=vert.set,xscrollcommand=hori.set)
            viewer.grid_rowconfigure(0,weight=1)
            viewer.grid_columnconfigure(0,weight=1)
            self.canvas.grid(row=0,column=0,sticky='nsew')
            vert.grid(row=0,column=1,sticky='ns')
            hori.grid(row=1,column=0,sticky='ew')
            self.canvas.bind('<ButtonPress-1>',self.on_canvas_press)
            self.canvas.bind('<B1-Motion>',self.on_canvas_drag)
            self.canvas.bind('<ButtonRelease-1>',self.on_canvas_release)
            self.canvas.bind('<Double-Button-1>',self.on_canvas_double)
            self.canvas.bind('<Button-3>',self.on_canvas_context)
            self.canvas.bind('<Configure>',lambda e:self.render())

        self.info=tk.StringVar(value='選取模式：拖框可多選、拖曳移動、右下角縮放；雙擊文字直接編輯。')
        self.set_mode('select')
        if self.shared_canvas is None:
            tk.Label(self.win,textvariable=self.info,bg=BG,fg='#D3E2FA',anchor='w',
                     font=(self.font_family,9)).pack(fill='x',padx=10,pady=5)
        self._bind_shortcut('<Control-z>',lambda e:self.undo())
        self._bind_shortcut('<Control-y>',lambda e:self.redo())
        self._bind_shortcut('<Control-Shift-S>',lambda e:self.save_as())
        self._bind_shortcut('<Escape>',self._escape)
        self._bind_shortcut('<Delete>',self._delete_keyboard)
        self._bind_shortcut('<BackSpace>',self._delete_keyboard)
        self._bind_shortcut('<Control-a>',self.select_all)
        self._bind_shortcut('<Prior>', lambda e: self.step_page(-1))
        self._bind_shortcut('<Next>', lambda e: self.step_page(1))
        self._bind_shortcut('<Shift-F10>', self.on_keyboard_context)
        if self.embedded:
            self._bind_shortcut('<Control-s>',lambda e:(self.save_edited(), 'break')[1])
            self._bind_shortcut('<Control-e>',lambda e:'break')
        self.refresh_pages()

    def _bind_shortcut(self, sequence, handler):
        target=self.parent.winfo_toplevel() if self.embedded else self.win
        if self.embedded and sequence not in self._shortcuts_previous:
            self._shortcuts_previous[sequence]=target.bind(sequence)
        target.bind(sequence,handler)

    def _close_editor(self):
        if self.embedded:
            # Drain queued geometry callbacks before destroying packed editor widgets.
            try:self.win.update_idletasks()
            except tk.TclError:pass
            for widget in (self._editor_commandbar,self._editor_toolbar_canvas):
                try:widget.unbind('<Configure>')
                except tk.TclError:pass
            target=self.parent.winfo_toplevel()
            for sequence,old in self._shortcuts_previous.items():
                target.bind(sequence,old)
            self._shortcuts_previous.clear()
        if self.shared_canvas is not None:
            # Remove editor paint BEFORE restoring signing bindings.  The main
            # window will redraw its current PDF upon on_exit.
            if self.formatbar_visible:
                self.formatbar.pack_forget()
                self.formatbar_visible = False
            self.formatbar.destroy()
            for key, old in self._shared_canvas_previous.items():
                if old:
                    self.canvas.bind(key, old)
                else:
                    self.canvas.unbind(key)
            self.canvas.configure(background=self._shared_canvas_color or '#18283E',
                                  cursor='')
            self._hidden_editor_controls.destroy()
        self.session.close()
        if self._toolbar_host is not None:
            self._commandbar_shell.destroy()
        if self.shared_canvas is None:
            self.win.destroy()
        if self._on_exit:self._on_exit()

    def _delete_keyboard(self, event):
        try:
            if event.widget.winfo_class() in ('Entry','TEntry','Text',
                                                  'Spinbox','TSpinbox','TCombobox'):
                return None
        except (AttributeError, tk.TclError):
            pass
        return self.delete_selection()

    _EDITOR_ICON_MAP = {
        '選取':'pointer', '文字':'text', '圖片':'image', '刪除選取':'trash', '頁面＋':'page-add',
        '合併':'merge', '分割':'split', '↶':'undo', '↷':'redo',
        '－':'zoom-out', '＋':'zoom-in', '符合':'fit-window',
        '另存編輯稿':'save', '儲存編輯':'save', '套用編輯':'apply-edit', '關閉工具列':'dismiss', '↑':'up', '↓':'down',
        '頁面工具':'page', '跨文件頁面':'merge', '文件工具':'advanced',
        '刪頁':'trash', '旋轉':'rotate',
        '文字簽名':'pen', '高亮':'highlight', '註解':'comment', '搜尋':'search',
        '表單':'form', '進階':'advanced',
    }

    def _toolbar_separator(self, parent, purpose):
        # Visible category separation without adding a second toolbar row.
        spacer=tk.Frame(parent,bg=self._bar_color,width=16,height=28)
        spacer.pack(side='left')
        tk.Frame(spacer,bg=self._edge_color,width=1,height=22).place(relx=.5,rely=.5,anchor='center')
        self._editor_tooltips.append(bind_tooltip(spacer, purpose))
        tk.Label(parent,text=purpose,bg=self._bar_color,fg=self._subtle_color,font=(self.font_family,9)).pack(side='left',padx=(0,3))
        return spacer

    def _tool_btn(self,bar,caption,command,help_text='',prominent=False,padx=2):
        """Icon-first commands with consistent DPI scale and hover labels."""
        icon_name = self._EDITOR_ICON_MAP.get(caption)
        photo = None
        if icon_name:
            image = load_theme_icon(icon_name, 20)
            if image is None:
                ms_icons={'選取':'cursor','文字':'text_font','圖片':'image','刪除選取':'delete',
                          '↶':'arrow_undo','↷':'arrow_redo','搜尋':'search','高亮':'highlight',
                          '儲存編輯':'save','套用編輯':'save','關閉工具列':'dismiss'}
                icon_color = '#FFFFFF' if prominent else self._text_color
                image = fluent_icon(ms_icons[caption], 20, icon_color) if caption in ms_icons else None
            photo = ImageTk.PhotoImage(image if image is not None else draw_icon(icon_name, 20), master=self.win)
            self._editor_icons.append(photo)
        props = dict(command=command,
            bg=self._active_bg if prominent else self._btn_bg,
            fg='#FFFFFF' if prominent else self._btn_fg,
            activebackground=self._active_bg if prominent else self._btn_hover,
            activeforeground='#FFFFFF' if prominent else self._btn_fg,
            relief='flat',borderwidth=0,highlightthickness=1,
            highlightbackground=self._active_bg if prominent else self._btn_edge,
            cursor='hand2',
            font=(self.font_family,10,'bold'),
            padx=6,pady=3)
        if photo:
            props.update(image=photo)
            if prominent or caption in ('選取','文字','圖片','高亮','搜尋','表單','進階','頁面工具','儲存編輯','套用編輯','關閉工具列'):
                props.update(text=caption,compound='left')
        else:
            props.update(text=caption)
        button = tk.Button(bar, **props)
        button.pack(side='left', padx=padx, pady=3)
        if hasattr(self, '_responsive_buttons'):
            self._responsive_buttons.append((button, {
                'caption': caption,
                'prominent': prominent,
                'has_icon': bool(photo),
                'collapsible_text': (not prominent) and caption in (
                    '選取', '文字', '圖片', '高亮', '搜尋', '表單', '進階', '頁面工具'
                ),
            }))
        if help_text:
            self._editor_tooltips.append(bind_tooltip(button, help_text))
        return button

    def set_mode(self, mode):
        if self._inline is not None:
            self._cancel_inline()
        self.mode = mode
        for key, button in getattr(self, '_mode_buttons', {}).items():
            is_sel = key == mode
            button.configure(bg=self._active_bg if is_sel else self._btn_bg,
                             fg='#FFFFFF' if is_sel else self._btn_fg)
        if hasattr(self,'_typed_signature_button'):
            is_sel = mode == 'typed_signature'
            self._typed_signature_button.configure(
                bg=self._active_bg if is_sel else self._btn_bg,
                fg='#FFFFFF' if is_sel else self._btn_fg)
        explanations = {
            'select':'選取：點選物件、空白處框選多個；Shift 加選，拖曳移動，右下角縮放；雙擊文字可直接編輯。',
            'text':'文字：在頁面點一下或拉出文字框，直接輸入；雙擊原有文字也能修改。',
            'image':'圖片：在頁面點一下或拉出位置加入圖片；返回選取模式可拖拉縮放。',
            'typed_signature':'文字簽名：點選頁面輸入姓名，將加入可編輯的文字外觀；仍需正式憑證簽署。',
            'highlight':'高亮：直接點選 PDF 文字加入可編輯的高亮註記。',
            'underline':'底線：點選 PDF 文字加入底線。',
            'strikeout':'刪除線：點選 PDF 文字加入刪除線。',
            'note':'便利貼：點頁面新增註解。',
            'stamp':'圖章：點頁面放置圖章。',
            'rect':'矩形：在頁面拖曳畫出矩形。',
            'circle':'圓形：在頁面拖曳畫圓。',
            'line':'線條：在頁面拖曳畫線。',
            'arrow':'箭頭：在頁面拖曳畫箭頭。',
            'form_text':'表單：拖出新的文字欄位。',
            'form_checkbox':'表單：拖出核取方塊。',
        }
        self.info.set(explanations.get(mode, ''))
        if hasattr(self, 'canvas'):
            self._draw_selection()

    def _escape(self, event=None):
        if self._inline is not None:
            self._cancel_inline()
        elif self._gesture:
            self._gesture = None
            self._draw_selection()
        else:
            self.selected = []
            self.set_mode('select')
        return 'break'

    def refresh_pages(self,select=None):
        if select is not None:self.page_index=max(0,min(select,self.session.page_count-1))
        self.page_index=max(0,min(self.page_index,self.session.page_count-1))
        self.pagelist.delete(0,'end')
        for n in range(self.session.page_count):
            self.pagelist.insert('end',f'  {n+1:>3}  第 {n+1} 頁')
        self.pagelist.selection_set(self.page_index)
        self.pagelist.see(self.page_index)
        self.render()

    def goto_page_index(self, target):
        if self._inline is not None:
            self._apply_inline()
            if self._inline is not None:
                return 'break'
        clamped = max(0, min(int(target), self.session.page_count - 1))
        if clamped != self.page_index:
            self.page_index = clamped
            self.selected = []
            self.refresh_pages(select=clamped)
        else:
            self.render()
        return 'break'

    def step_page(self, delta):
        return self.goto_page_index(self.page_index + int(delta))

    def on_page_select(self,event=None):
        sel=self.pagelist.curselection()
        if sel:
            self.page_index=sel[0]
            self.selected=[]
            self._cancel_inline()
            self.render()

    def on_page_drag_start(self,event):
        self._list_drag_origin=self.pagelist.nearest(event.y)

    def on_page_drag_end(self,event):
        source=self._list_drag_origin
        self._list_drag_origin=None
        if source is None:return
        target=self.pagelist.nearest(event.y)
        if source!=target and 0<=source<self.session.page_count and 0<=target<self.session.page_count:
            self._execute(lambda:self.session.move_page(source,target),select=target)

    def render(self):
        if not self.win.winfo_exists() or self.session.page_count==0:return
        import pymupdf
        from PIL import Image, ImageTk
        page=self.session.doc[self.page_index]
        cw=max(self.canvas.winfo_width()-18,100)
        ch=max(self.canvas.winfo_height()-18,100)
        if self.fit:
            scale=max(.15,min(cw/page.rect.width,ch/page.rect.height,2.0))
            self.scale=scale
        else:scale=self.scale
        # Avoid enormous RGBA/RGB allocations for poster-sized PDF pages.
        scale=min(scale,(6_000_000/max(1,page.rect.width*page.rect.height))**.5)
        self.scale=scale
        pix=page.get_pixmap(matrix=pymupdf.Matrix(scale,scale),alpha=False)
        img=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
        self._preview_rgb=img
        self._preview=ImageTk.PhotoImage(img,master=self.win)
        self.canvas.delete('all')
        x=max(10,(cw-pix.width)/2)
        y=max(10,(ch-pix.height)/2)
        self._canvas_origin=(x,y)
        self.canvas.create_image(x,y,image=self._preview,anchor='nw')
        self.canvas.create_rectangle(x,y,x+pix.width,y+pix.height,outline='#72819c',width=1)
        self.canvas.configure(scrollregion=(0,0,max(self.canvas.winfo_width(),x+pix.width+12),max(self.canvas.winfo_height(),y+pix.height+12)))
        # Only current-page thumbnail is rasterized; no eager N-page image cache.
        thumb_scale=min(118/page.rect.width,150/page.rect.height,1)
        thumb=page.get_pixmap(matrix=pymupdf.Matrix(thumb_scale,thumb_scale),alpha=False)
        self._thumbnail=ImageTk.PhotoImage(Image.frombytes('RGB',(thumb.width,thumb.height),thumb.samples),master=self.win)
        self.thumbnail_label.configure(image=self._thumbnail)
        if hasattr(self, '_editor_page_var'):
            self._editor_page_var.set(f'{self.page_index + 1} / {self.session.page_count}')
        if self._shared_page_callback is not None:
            self._shared_page_callback(self.page_index, self.session.page_count, self.scale)
        try:
            self._objects = self.session.editable_objects(self.page_index)
        except Exception as exc:
            logging.exception('Could not enumerate editable PDF objects on page %s',
                              self.page_index+1)
            self._objects = []
            if hasattr(self,'info'):
                self.info.set('這一頁的文字物件讀取失敗：'+str(exc)[:120])
        self.selected = [i for i in self.selected if i < len(self._objects)]
        self._draw_selection()
        if self._inline is not None:
            inl = self._inline
            frame = inl.get('frame')
            if frame is not None and frame.winfo_exists():
                r = inl['rect']
                xx, yy = self._screen((r[0], r[1]))
                inl['canvas_id'] = self.canvas.create_window(
                    max(2, xx - 2), max(2, yy - 2), window=frame, anchor='nw',
                    width=max(28, round(inl['width'] * self.scale) + 12),
                    height=max(20, round(inl['height'] * self.scale) + 6),
                    tags='editor-inline')
                if inl.get('existing'):
                    self._redraw_inline()
                else:
                    size_px = max(8, round(float(inl['font_size']) * self.scale))
                    try:
                        inl['edit'].configure(font=(self.font_family, -size_px))
                    except tk.TclError:
                        pass
                    self._auto_resize_new_inline()
            else:
                self._inline = None

    def _coord(self,event):
        x,y=self._canvas_origin
        px=(self.canvas.canvasx(event.x)-x)/self.scale
        py=(self.canvas.canvasy(event.y)-y)/self.scale
        rect=self.session.doc[self.page_index].rect
        if not (0<=px<=rect.width and 0<=py<=rect.height):return None
        return (px,py)

    def _execute(self,fn,select=None):
        if self._inline is not None:
            self._apply_inline()
            if self._inline is not None:
                return False
        try:
            fn()
            self.selected = []
            self.refresh_pages(select=select)
            self.info.set('已修改 PDF 編輯稿（尚未憑證簽署）。按「另存編輯稿」後，回主視窗簽署。')
            return True
        except Exception as exc:
            messagebox.showerror('PDF 編輯未完成',str(exc),parent=self.win)
            return False

    def _screen(self, xy):
        x, y = self._canvas_origin
        return (x + xy[0] * self.scale, y + xy[1] * self.scale)

    def _screen_rect(self, rect):
        a = self._screen((rect[0],rect[1]))
        b = self._screen((rect[2],rect[3]))
        return (*a,*b)

    def _selected(self):
        return [self._objects[i] for i in self.selected if i < len(self._objects)]

    def plugin_selection(self):
        """Return bounded descriptive selection data, never live editor objects."""
        objects = self._selected()
        if len(objects) > 256:
            raise ValueError('選取物件超過 256 個，請縮小選取範圍。')
        items = []
        for obj in objects:
            kind = obj.get('kind')
            rect = obj.get('rect')
            if kind not in ('text', 'image', 'annotation', 'form') or rect is None or len(rect) != 4:
                raise ValueError('無法辨識選取物件，請重新選取。')
            bounds = [float(value) for value in rect]
            if not all(math.isfinite(value) for value in bounds):
                raise ValueError('選取物件座標無效。')
            entry = {'kind':kind, 'rect':bounds}
            if kind == 'text':
                text = obj.get('text', '')
                if not isinstance(text, str) or len(text) > 10000:
                    raise ValueError('選取文字過長或格式無效。')
                entry['text'] = text
            items.append(entry)
        if sum(len(item.get('text', '')) for item in items) > 100000:
            raise ValueError('選取文字過長，請縮小選取範圍。')
        return {'page':self.page_index, 'coordinate_space':'display_points', 'items':items}

    def _selection_box(self):
        items = self._selected()
        if not items:
            return None
        return (min(item['rect'][0] for item in items),
                min(item['rect'][1] for item in items),
                max(item['rect'][2] for item in items),
                max(item['rect'][3] for item in items))

    def _draw_selection(self, rectangle=None, delta=None, scale=None):
        if not hasattr(self, 'canvas') or not self.canvas.winfo_exists():
            return
        self.canvas.delete('editor-selection')
        if rectangle:
            self.canvas.create_rectangle(*self._screen_rect(rectangle),
                   outline='#2878F0', fill='#B8D5FF', stipple='gray25',
                   width=1.5, dash=(5,3), tags='editor-selection')
        group = self._selection_box()
        if not group:
            self._update_formatbar()
            return
        shift_x, shift_y = delta or (0,0)
        factor = scale or 1.0
        gx, gy = group[0], group[1]
        for item in self._selected():
            x0,y0,x1,y1=item['rect']
            preview = (gx+(x0-gx)*factor+shift_x, gy+(y0-gy)*factor+shift_y,
                       gx+(x1-gx)*factor+shift_x, gy+(y1-gy)*factor+shift_y)
            self.canvas.create_rectangle(*self._screen_rect(preview),
                      outline='#2477E6', width=1.4, dash=(4,2),
                      tags='editor-selection')
        outline=(gx+shift_x,gy+shift_y,
                 gx+(group[2]-gx)*factor+shift_x,
                 gy+(group[3]-gy)*factor+shift_y)
        a,b,c,d=self._screen_rect(outline)
        self.canvas.create_rectangle(a,b,c,d,outline='#1566CE',width=2,
                                     tags='editor-selection')
        for x,y in ((a,b),(c,b),(a,d),(c,d)):
            self.canvas.create_rectangle(x-4,y-4,x+4,y+4,
                fill='#FFFFFF',outline='#1566CE',width=1,
                tags='editor-selection')
        self.canvas.tag_raise('editor-selection')
        self._update_formatbar()

    def _hit(self, xy, *, prefer_text=False, include_background=False):
        if xy is None:return None
        import pymupdf
        point=pymupdf.Point(*xy)
        matches=[]
        for index,item in enumerate(self._objects):
            rect=pymupdf.Rect(item['rect'])
            if (not include_background and item.get('kind')=='image' and
                rect.get_area() >= self.session.doc[self.page_index].rect.get_area()*.55):
                continue
            if rect.contains(point):
                matches.append((rect.get_area(),index))
        if not matches:return None
        # Annotation is a separate edit layer. Small pictures over printed text
        # are the second priority: clicking the inserted picture must not pick
        # the narrower background text span instead. Alt+click selects text.
        if prefer_text:
            text=[match for match in matches if self._objects[match[1]].get('kind')=='text']
            if text:return min(text)[1]
        forms=[match for match in matches if self._objects[match[1]].get('kind')=='form']
        if forms:return min(forms)[1]
        ann=[match for match in matches if self._objects[match[1]].get('kind')=='annotation']
        if ann:return min(ann)[1]
        page_rect=self.session.doc[self.page_index].rect
        overlay=[match for match in matches if self._objects[match[1]].get('kind')=='image'
                 and match[0] < page_rect.get_area()*.55]
        if overlay:return min(overlay)[1]
        return min(matches)[1]

    def _on_handle(self, xy):
        rect=self._selection_box()
        if xy is None or not rect:return False
        px,py=self._screen(xy)
        hx,hy=self._screen((rect[2],rect[3]))
        return abs(px-hx)<=10 and abs(py-hy)<=10

    @staticmethod
    def _marquee_hits(objects, rect, crossing=False):
        import pymupdf
        target=pymupdf.Rect(rect)
        found=[]
        for i,obj in enumerate(objects):
            current=pymupdf.Rect(obj['rect'])
            if obj.get('kind')=='image' and current.get_area()>target.get_area()*4:
                continue
            if ((crossing and (current & target).get_area()>0)
                    or (not crossing and target.contains(current))):
                found.append(i)
        return found

    def on_canvas_press(self,event):
        if self._inline is not None:
            self._apply_inline()
            return
        xy=self._coord(event)
        if xy is None:
            return
        additive=bool(getattr(event,'state',0)&0x0001)
        if self.mode == 'image':
            existing=self._hit(xy, include_background=True)
            if existing is not None and self._objects[existing]['kind']=='image':
                self.set_mode('select')
        if self.mode in ('highlight','underline','strikeout'):
            hit = self._hit(xy)
            if (self.mode == 'highlight' and hit is not None and
                    self._objects[hit].get('kind') == 'annotation' and
                    self._objects[hit].get('annot_type') == 'Highlight'):
                annotation = self._objects[hit]
                self._execute(lambda:self.session.delete_objects(self.page_index, [annotation]))
                return
            if hit is not None and self._objects[hit]['kind'] == 'text':
                self._execute(lambda:self.advanced.annotate_text(
                    self.page_index,[self._objects[hit]],self.mode,
                    self.highlight_color if self.mode=='highlight' else self.current_color))
            else:self.info.set('請點選 PDF 內的實際文字；掃描圖片請先執行 OCR。')
            return
        if self.mode in ('typed_signature','note','stamp'):
            self._create_at_point(xy)
            return
        if self.mode in ('rect','circle','line','arrow','form_text','form_checkbox'):
            self._gesture={'type':'tool_shape','shape':self.mode,'start':xy,'end':xy}
            return
        if self.mode in ('text','image'):
            if self.mode=='text' and self._hit(xy, prefer_text=True) is not None:
                hit=self._hit(xy, prefer_text=True)
                item=self._objects[hit]
                if item['kind']=='text':
                    self.selected=[hit]
                    self._draw_selection()
                    self._start_inline(item)
                    return
            self._gesture={'type':'insert_'+self.mode,'start':xy,'end':xy}
            return
        if self._on_handle(xy):
            self._gesture={'type':'resize','start':xy,'end':xy,
                           'box':self._selection_box()}
            return
        hit=self._hit(xy,prefer_text=bool(getattr(event,'state',0)&0x0008))
        if hit is not None:
            if additive:
                if hit in self.selected:self.selected.remove(hit)
                else:self.selected.append(hit)
                self._gesture=None
            elif self._objects[hit].get('kind')=='form':
                self.selected=[hit]
                self._gesture=None
            else:
                if hit not in self.selected:self.selected=[hit]
                self._gesture={'type':'move','start':xy,'end':xy}
            self.text_color_explicit = False
            self._format_changed = False
            if len(self.selected)==1 and self._objects[self.selected[0]].get('kind')=='text':
                self.font_size.set(max(6,min(72,round(self._objects[self.selected[0]].get('fontsize',12)))))
            self._draw_selection()
        else:
            if not additive:self.selected=[]
            self._gesture={'type':'marquee','start':xy,'end':xy,'add':additive}
            self._draw_selection()

    def on_canvas_drag(self,event):
        if not self._gesture:return
        g=self._gesture
        xy=self._coord(event)
        if xy is None:
            rect=self.session.doc[self.page_index].rect
            x,y=self._canvas_origin
            xy=(min(max((self.canvas.canvasx(event.x)-x)/self.scale,0),rect.width),
                min(max((self.canvas.canvasy(event.y)-y)/self.scale,0),rect.height))
        g['end']=xy
        kind=g['type']
        if kind=='move':
            self._draw_selection(delta=(xy[0]-g['start'][0],xy[1]-g['start'][1]))
        elif kind=='resize':
            box=g['box']
            ratio=max(.25,min(5.0,
                   (xy[0]-box[0])/max(1,box[2]-box[0])))
            self._draw_selection(scale=ratio)
        elif kind in ('marquee','insert_text','insert_image','tool_shape'):
            a,b=g['start'];c,d=xy
            self._draw_selection(rectangle=(min(a,c),min(b,d),max(a,c),max(b,d)))

    def on_canvas_release(self,event):
        g=self._gesture
        self._gesture=None
        if not g:return
        first=g['start']
        last=g.get('end',first)
        dx,dy=last[0]-first[0],last[1]-first[1]
        kind=g['type']
        if kind=='tool_shape':
            page=self.session.doc[self.page_index]
            x0,y0=min(first[0],last[0]),min(first[1],last[1])
            x1,y1=max(first[0],last[0]),max(first[1],last[1])
            if x1-x0<12:x1=min(page.rect.width-3,x0+100)
            if y1-y0<12:y1=min(page.rect.height-3,y0+55)
            rect=(x0,y0,x1,y1)
            if g['shape'].startswith('form_'):
                name=simpledialog.askstring('PDF 表單欄位','請輸入欄位名稱：',parent=self.win)
                if name:self._execute(lambda:self.advanced.create_form(
                    self.page_index,rect,name,'checkbox' if g['shape']=='form_checkbox' else 'text'))
            else:self._execute(lambda:self.advanced.shape(
                self.page_index,rect,g['shape'],self.current_color))
            return
        if kind=='marquee':
            rect=(min(first[0],last[0]),min(first[1],last[1]),
                  max(first[0],last[0]),max(first[1],last[1]))
            # Conventional CAD selection: left-to-right = enclosed only;
            # right-to-left = any intersecting object.
            hits=self._marquee_hits(self._objects,rect,crossing=last[0]<first[0])
            if abs(dx)<3 or abs(dy)<3:
                hits=[]
            self.selected=sorted(set(self.selected+hits)) if g.get('add') else hits
            self._draw_selection()
            self.info.set(f'已選取 {len(self.selected)} 個物件；可整組移動／縮放／刪除。' if self.selected
                else '拖曳空白處可框選；往左拖曳可選取與選框相交的物件。')
            return
        if kind=='move':
            if max(abs(dx),abs(dy))>=1.6 and self._selected():
                selected=self._selected()
                targets = [(v.get('text', ''), (v['rect'][0]+dx, v['rect'][1]+dy, v['rect'][2]+dx, v['rect'][3]+dy))
                           for v in selected if v.get('kind') == 'text']
                if self._execute(lambda:self.session.transform_objects(
                        self.page_index,selected,dx=dx,dy=dy)) and targets:
                    self._reselect_text_targets(targets)
            self._draw_selection()
            return
        if kind=='resize':
            box=g['box']
            factor=max(.25,min(5.0,(last[0]-box[0])/max(1,box[2]-box[0])))
            if abs(factor-1)>.02 and self._selected():
                selected=self._selected()
                ax, ay = box[0], box[1]
                targets = [
                    (v.get('text', ''), (
                        ax + (v['rect'][0] - ax) * factor,
                        ay + (v['rect'][1] - ay) * factor,
                        ax + (v['rect'][2] - ax) * factor,
                        ay + (v['rect'][3] - ay) * factor,
                    ))
                    for v in selected if v.get('kind') == 'text'
                ]
                if self._execute(lambda:self.session.transform_objects(
                    self.page_index,selected,scale=factor,anchor=box[:2])) and targets:
                    self._reselect_text_targets(targets)
            self._draw_selection()
            return
        if kind=='insert_text':
            x0,y0=min(first[0],last[0]),min(first[1],last[1])
            w,h=abs(dx),abs(dy)
            fs = max(6, min(72, int(self.font_size.get())))
            dragged = (w >= 30 or h >= 18)
            if not dragged:
                w = max(84, fs * 6.5)
                h = max(18, fs * 1.45)
            else:
                w = max(48, w)
                h = max(18, h)
            page=self.session.doc[self.page_index]
            rect=(x0,y0,min(page.rect.width-3,x0+w),
                        min(page.rect.height-3,y0+h))
            self._start_inline(None,rect,auto_grow=not dragged)
            return
        if kind=='insert_image':
            filename=filedialog.askopenfilename(parent=self.win,title='選擇插入圖片',
                 filetypes=[('圖片','*.png *.jpg *.jpeg *.bmp *.tif *.tiff'),('所有檔案','*.*')])
            if filename:
                width=max(30,abs(dx)) if abs(dx)>10 else 180
                img_x,img_y=min(first[0],last[0]), min(first[1],last[1])
                completed=self._execute(lambda:self.session.insert_image(self.page_index,
                                 img_x,img_y,filename,width=width,
                                 height=max(10,abs(dy)) if abs(dy)>10 else None))
                if completed:
                    self.set_mode('select')
                    inserted=self._hit((img_x+2,img_y+2))
                    if inserted is not None and self._objects[inserted]['kind']=='image':
                        self.selected=[inserted]
                        self._draw_selection()
                    self.info.set('圖片已插入；拖曳移動、右下角縮放，右鍵可替換或刪除。')

    def on_canvas_context(self, event):
        # Windows-like contextual actions on the SAME PDF canvas.
        if self._inline is not None:
            self._apply_inline()
        xy=self._coord(event)
        if xy is not None:
            hit=self._hit(xy)
            if hit is not None and hit not in self.selected:
                self.selected=[hit]
                self.set_mode('select')
            elif hit is None:
                self.selected=[]
            self._draw_selection()
        menu=tk.Menu(self.canvas,tearoff=False,font=(self.font_family,10))
        selected=self._selected()
        if selected:
            first=selected[0]
            kind=first['kind']
            if len(selected)==1 and kind=='image':
                # edit_image contains a dedicated image-only redaction which
                # preserves any text underlaid by the photo/stamp.
                menu.add_command(label='圖片｜移動／調整大小…', command=lambda:self._move_image(first))
                menu.add_command(label='圖片｜替換…', command=lambda:self._replace_image(first))
                menu.add_separator()
            elif len(selected)==1 and kind=='text':
                menu.add_command(label='文字｜直接編輯', command=lambda:self._start_inline(first))
                menu.add_command(label='文字｜高亮', command=self.mark_highlight)
                menu.add_separator()
            elif len(selected)==1 and kind=='annotation':
                menu.add_command(label='註解｜選取與調整',command=lambda:self.set_mode('select'))
                menu.add_separator()
            menu.add_command(label='刪除選取物件  Delete',command=self.delete_selection)
            menu.add_command(label='全選本頁物件  Ctrl+A',command=self.select_all)
        else:
            menu.add_command(label='選取／移動物件',command=lambda:self.set_mode('select'))
            menu.add_command(label='插入圖片…',command=lambda:self.set_mode('image'))
            menu.add_command(label='插入文字',command=lambda:self.set_mode('text'))
            menu.add_separator()
            menu.add_command(label='全選本頁物件  Ctrl+A',command=self.select_all)
        menu.add_separator()
        menu.add_command(label='復原  Ctrl+Z',command=self.undo)
        menu.add_command(label='重做  Ctrl+Y',command=self.redo)
        if self._plugin_context_callback is not None:
            menu.add_separator()
            plugins = tk.Menu(menu, tearoff=False)
            self._plugin_context_callback(plugins)
            menu.add_cascade(label='外掛文件命令（先套用編輯）', menu=plugins)
        menu.add_separator()
        menu.add_command(label='套用編輯並回到簽署工具列',command=self.save_for_signing)
        try:
            menu.tk_popup(event.x_root,event.y_root)
        finally:
            menu.grab_release()
        return 'break'

    def on_keyboard_context(self,event=None):
        x=self.canvas.winfo_rootx()+self.canvas.winfo_width()//2
        y=self.canvas.winfo_rooty()+self.canvas.winfo_height()//2
        context=type('ContextEvent',(),{'x_root':x,'y_root':y,
                   'x':self.canvas.winfo_width()//2,'y':self.canvas.winfo_height()//2})()
        return self.on_canvas_context(context)

    def on_canvas_double(self,event):
        xy=self._coord(event)
        hit=self._hit(xy)
        self._gesture=None
        if hit is not None and self._objects[hit]['kind']=='annotation':
            obj=self._objects[hit]
            if obj.get('annot_type')=='FreeText':
                self.selected=[hit]
                self._draw_selection()
                self._start_inline(obj)
            elif obj.get('annot_type')=='Text':
                current=obj.get('text','')
                value=simpledialog.askstring('修改註解','直接修改註解內容：',
                         initialvalue=current,parent=self.win)
                if value and value!=current:
                    self._execute(lambda:self.advanced.update_note(
                            self.page_index,obj['xref'],value))
            return 'break'
        if hit is not None and self._objects[hit]['kind']=='form':
            self.selected=[hit]
            self._draw_selection()
            self._start_inline(self._objects[hit])
            return 'break'
        if hit is not None and self._objects[hit]['kind']=='text':
            self.selected=[hit]
            self._draw_selection()
            self._start_inline(self._objects[hit])
            return 'break'
        if hit is None:
            try:
                searchable=bool(self.session.doc[self.page_index].get_text().strip())
            except Exception:
                searchable=False
            if not searchable:
                if messagebox.askyesno('這不是可編輯文字',
                    '這一頁沒有可搜尋的文字層；畫面上的字可能是掃描圖片或文字外框。\n\n'
                    '要開啟 OCR，先建立可搜尋文字層嗎？原稿不會被覆寫。',parent=self.win):
                    self.ocr_document()
            else:
                messagebox.showinfo('無法直接選取這段內容',
                    '此位置不是獨立的 PDF 文字物件，可能是文字外框、圖片或特殊合成內容。\n'
                    '請嘗試拖曳選取；若仍無法選取，可使用 OCR 或新增文字覆蓋。',parent=self.win)
        return 'break'

    def _inline_background(self,rect):
        """Estimate the page color around a word so the editor has no white box."""
        image=getattr(self,'_preview_rgb',None)
        if image is None:return '#FFFFFF'
        x0=max(0,int(rect[0]*self.scale));y0=max(0,int(rect[1]*self.scale))
        x1=min(image.width-1,max(x0,int(rect[2]*self.scale)))
        y1=min(image.height-1,max(y0,int(rect[3]*self.scale)))
        points=((x0,max(0,y0-2)),(x1,max(0,y0-2)),
                (x0,min(image.height-1,y1+2)),(x1,min(image.height-1,y1+2)))
        colors=[image.getpixel(point) for point in points]
        rgb=tuple(sorted(color[channel] for color in colors)[len(colors)//2]
                  for channel in range(3))
        return '#%02X%02X%02X'%rgb

    def _inline_foreground(self, item):
        if item and item.get('ocr_text') and item.get('rect'):
            try:
                page = self.session.doc[self.page_index]
                import pymupdf
                _, fg = self.session._sample_raster_colors(page, pymupdf.Rect(item.get('source_rect', item['rect'])))
                return '#%02X%02X%02X' % tuple(max(0, min(255, round(v * 255))) for v in fg)
            except Exception:
                pass
        color=item.get('color',0) if item else 0
        if isinstance(color,int):
            return '#%06X'%(color&0xFFFFFF)
        if isinstance(color,str) and len(color)==7 and color.startswith('#'):
            return color
        return '#1A2638'

    def _redraw_inline(self,event=None):
        """Keep the embedded Entry sized to fit typed text and zoomed scale."""
        item=self._inline
        if not item or not item.get('existing') or item.get('canvas_id') is None:
            return
        try:
            value=item['edit'].get()
            size_px=max(8, round(float(item['font_size']) * self.scale))
            font=tkfont.Font(family=self.font_family, size=-size_px)
            item['edit'].configure(font=(self.font_family, -size_px))
            rect=item['rect']
            xx, yy = self._screen((rect[0], rect[1]))
            measured_w = font.measure(value) + 20
            width = max(28, round(item['width'] * self.scale) + 12, measured_w)
            height = max(20, round(item['height'] * self.scale) + 6, size_px + 8)
            self.canvas.coords(item['canvas_id'], max(2, xx - 2), max(2, yy - 2))
            self.canvas.itemconfigure(item['canvas_id'], width=width, height=height)
        except tk.TclError:
            return

    def _auto_resize_new_inline(self, event=None):
        """Smoothly grow the Word-like inline text box to fit typed content."""
        item = getattr(self, '_inline', None)
        if not item or item.get('existing') or item.get('canvas_id') is None:
            return
        try:
            text = item['edit'].get('1.0', 'end-1c')
            size_px = max(8, round(float(item['font_size']) * self.scale))
            font = tkfont.Font(family=self.font_family, size=-size_px)
            lines = text.split('\n') or ['']
            page_rect = self.session.doc[self.page_index].rect
            max_w_pt = max(40.0, page_rect.width - item['rect'][0] - 4.0)
            max_h_pt = max(18.0, page_rect.height - item['rect'][1] - 4.0)
            if item.get('auto_grow', True):
                longest_px = max((font.measure(line) for line in lines), default=0)
                desired_w_pt = max(item['min_width'], (longest_px + 22) / max(0.1, self.scale))
                w_pt = min(desired_w_pt, max_w_pt)
            else:
                w_pt = item['width']
            line_h_px = max(size_px + 5, font.metrics('linespace') + 3)
            # Account for wrapped lines when text exceeds current box width
            avail_px = max(24.0, w_pt * self.scale - 10.0)
            visual_lines = sum(max(1, math.ceil(max(1, font.measure(line)) / avail_px)) for line in lines)
            desired_h_pt = max(item['min_height'], (visual_lines * line_h_px + 8) / max(0.1, self.scale))
            h_pt = min(desired_h_pt, max_h_pt)
            item['width'] = w_pt
            item['height'] = h_pt
            item['rect'] = (item['rect'][0], item['rect'][1],
                            item['rect'][0] + w_pt, item['rect'][1] + h_pt)
            self.canvas.itemconfigure(
                item['canvas_id'],
                width=max(24, round(w_pt * self.scale)),
                height=max(20, round(h_pt * self.scale)))
        except (tk.TclError, ValueError):
            pass

    def _start_inline(self,item=None,rect=None,auto_grow=True):
        """Direct text editing ON the rendered PDF page, not a modal dialog."""
        if self._inline is not None:
            self._cancel_inline()
        if item is not None and item.get('kind') == 'text':
            item = self.session.inline_text_run(self.page_index, item)
        if item is not None:
            rect=item['rect']
            raw_fs = float(item.get('fontsize', 11))
            if item.get('ocr_text'):
                box_h = max(6.0, float(rect[3]) - float(rect[1]))
                raw_fs = min(raw_fs, max(6.0, box_h * 0.9))
            self.font_size.set(max(6, min(72, round(raw_fs))))
            content=item['text']
        else:
            content=''
        if rect is None:return
        existing=item is not None
        font_size=max(6,min(72,int(self.font_size.get())))
        max_right=self.session.doc[self.page_index].rect.width-rect[0]-3
        if existing:
            width=max(40,min(float(rect[2])-float(rect[0])+8,350))
            if item.get('ocr_text'):
                width=max(8, min(float(rect[2])-float(rect[0])+2, 350))
            width=min(width,max_right)
            height=max(18,float(rect[3])-float(rect[1])+4)
            if item.get('ocr_text'):
                height=max(8,float(rect[3])-float(rect[1])+1)
        else:
            width=min(max(48.0, float(rect[2])-float(rect[0])), max_right)
            height=max(18.0, float(rect[3])-float(rect[1]))
        # Small 8–10 pt PDF words commonly have an 11–18 px box.  The previous
        # 20 px cutoff silently cancelled editing for those visible words.
        if width<8 or height<8:return
        background=self._inline_background(rect)
        fg_color = self._inline_foreground(item) if existing else self.current_color
        size_px = max(8, round(font_size * self.scale))
        if existing:
            # Native visible Entry placed directly over the text so mouse click,
            # drag-selection, and IME caret placement work accurately.
            box = tk.Frame(self.canvas, bg='#7BAEE8', bd=0, padx=1, pady=1)
            edit = tk.Entry(box, bg=background, fg=fg_color,
                            insertbackground='#1769D1', insertwidth=2,
                            selectbackground='#9CC8FF', selectforeground=fg_color,
                            relief='flat', bd=0, highlightthickness=0,
                            font=(self.font_family, -size_px))
            edit.pack(fill='both', expand=True)
        else:
            # Word-like seamless inline editor: blends with page background,
            # thin subtle focus border, pixel-sized and auto-grows as you type.
            box = tk.Frame(self.canvas, bg='#7BAEE8', bd=0, padx=1, pady=1)
            edit = tk.Text(box, wrap='word', undo=True, bg=background, fg=fg_color,
                           insertbackground='#1769D1', insertwidth=2,
                           relief='flat', bd=0, padx=3, pady=1,
                           highlightthickness=0,
                           font=(self.font_family, -size_px))
            edit.pack(fill='both', expand=True)
        xx, yy = self._screen((rect[0], rect[1]))
        canvas_id = self.canvas.create_window(
            max(2, xx - 2), max(2, yy - 2), window=box, anchor='nw',
            width=max(28, round(width * self.scale) + 12),
            height=max(20, round(height * self.scale) + 6),
            tags='editor-inline')
        self._inline={'frame':box,'edit':edit,'item':item,'rect':rect,
                      'canvas_id':canvas_id,'font_size':font_size,
                      'initial_font_size':font_size,
                      'existing':existing,'width':width,'height':height,
                      'min_width':width,'min_height':height,
                      'auto_grow':bool(auto_grow),
                      'background':background,
                      'foreground':self._inline_foreground(item)}
        edit.insert(0,content) if existing else edit.insert('1.0',content)
        edit.focus_set()
        self.win.after_idle(edit.focus_force)
        if existing:
            edit.icursor('end')
            self._redraw_inline()
            edit.bind('<KeyRelease>',self._redraw_inline)
            edit.bind('<Return>',lambda e:self._apply_inline() or 'break')
        else:
            edit.bind('<KeyRelease>',self._auto_resize_new_inline)
            edit.bind('<Return>',lambda e:self._apply_inline() or 'break')
            edit.bind('<Shift-Return>',lambda e:(edit.insert('insert','\n'), self._auto_resize_new_inline(), 'break')[2])
            edit.bind('<Control-Return>',lambda e:self._apply_inline() or 'break')
        edit.bind('<Escape>',lambda e:self._cancel_inline() or 'break')
        self.info.set('原位文字編輯：直接輸入，Enter 或點其他位置套用，Esc 取消。'
                      if existing else '直接打字即可插入文字：Enter 套用、Shift+Enter 換行、Esc 取消。')

    def _update_inline_font(self, *args):
        item = getattr(self, '_inline', None)
        if item:
            try:
                size = max(6, min(72, int(self.font_size.get())))
                if item.get('existing'):
                    item['font_size'] = size
                    self._redraw_inline()
                else:
                    item['font_size'] = size
                    item['edit'].configure(font=(self.font_family,
                                            -max(8, round(size*self.scale))))
                    self._auto_resize_new_inline()
            except (ValueError, tk.TclError):
                pass

    def _commit_font_size(self, event=None):
        if self._inline is None:
            selected=[v for v in self._selected() if v.get('kind') == 'text']
            try:size=int(self.font_size.get())
            except (ValueError,tk.TclError):size=None
            if size is not None and selected and any(abs(size-v.get('fontsize',size))>.3 for v in selected):
                self.apply_selected_format(use_font_size=True)
        return 'break' if event is not None and getattr(event, 'keysym', '') == 'Return' else None

    def _cancel_inline(self):
        item=self._inline
        self._inline=None
        if item:
            try:self.canvas.delete('editor-inline')
            except Exception:pass
            try:item['frame'].destroy()
            except Exception:pass

    def _apply_inline(self):
        item=self._inline
        if not item:return 'break'
        try:
            text=(item['edit'].get() if isinstance(item['edit'],tk.Entry)
                  else item['edit'].get('1.0','end-1c'))
        except tk.TclError:
            return 'break'
        try:
            size=max(6,min(72,int(self.font_size.get())))
        except Exception:
            size=item['font_size']
        try:
            if item['item'] is not None:
                span=item['item']
                kind=span.get('kind','text')
                if kind=='form':
                    self.advanced.update_form_widget(self.page_index,span['xref'],text)
                elif kind=='annotation':
                    if not text.strip():
                        raise ValueError('註解文字不可為空')
                    self.advanced.update_note(self.page_index,span['xref'],text)
                elif not text.strip():
                    if not messagebox.askyesno('清除文字','確定刪除這段文字？',parent=self.win):
                        return 'break'
                    self.session.remove_span(self.page_index,span)
                else:
                    font_changed = (size != item.get('initial_font_size', size))
                    if text != span['text'] or font_changed or self._format_changed:
                        eff_size = size if font_changed else float(span.get('fontsize', size))
                        self.session.replace_span(self.page_index, span, text, fontsize=eff_size,
                            box_width=max(25, item['rect'][2] - item['rect'][0] + 6),
                            color=self.current_color if self.text_color_explicit else None,
                            bold=self.text_bold, italic=self.text_italic, align=self.text_align, font_family=self.format_font.get())
                    else:
                        self._cancel_inline()
                        self._format_changed = False
                        self.selected = []
                        self.render()
                        return 'break'
            elif text.strip():
                r=item['rect']
                self.session.insert_text(self.page_index,r[0],r[1],text,
                     fontsize=size,width=r[2]-r[0],height=r[3]-r[1],
                     color=self.current_color,bold=self.text_bold,
                     italic=self.text_italic,align=self.text_align,font_family=self.format_font.get())
        except Exception as exc:
            messagebox.showerror('文字未套用',str(exc),parent=self.win)
            return 'break'
        reselect_targets = []
        if text.strip():
            span_obj = item.get('item')
            if span_obj is None or span_obj.get('kind', 'text') == 'text':
                reselect_targets = [(text.rstrip('\n'), tuple(item['rect']))]
        self._cancel_inline()
        self._format_changed=False
        self.selected=[]
        self.refresh_pages()
        if reselect_targets:
            self._reselect_text_targets(reselect_targets)
        self.info.set('文字已更新到 PDF 預覽（編輯稿尚未數位簽署）。')
        return 'break'

    def delete_selection(self):
        if self._inline is not None:return 'break'
        current=self._selected()
        if current:
            if any(item.get('kind')=='form' for item in current):
                messagebox.showinfo('表單欄位',
                    '表單欄位可雙擊修改內容；若要刪除欄位，請使用「文件工具 → 表單」。',parent=self.win)
                return 'break'
            if self._execute(lambda:self.session.delete_objects(self.page_index,current)):
                self.info.set(f'已刪除 {len(current)} 個選取物件；Ctrl+Z 可復原。')
        return 'break'

    def select_all(self,event=None):
        if self._inline is not None:return None
        if self.mode!='select':self.set_mode('select')
        page_area = self.session.doc[self.page_index].rect.get_area()
        import pymupdf
        self.selected = [
            i for i, obj in enumerate(self._objects)
            if not (obj.get('kind') == 'image' and pymupdf.Rect(obj['rect']).get_area() >= page_area * 0.55)
        ]
        self._draw_selection()
        self.info.set(f'已選取本頁 {len(self.selected)} 個物件，拖曳可整組移動。')
        return 'break'

    def on_canvas_click(self, event):
        """Legacy mouse-click hook retained for callers from earlier versions."""
        return self.on_canvas_press(event)

    def _move_image(self,image):
        old=image['rect']
        new_x=simpledialog.askfloat('圖片水平位置','左上角 X（PDF 點數）：',
             initialvalue=round(old[0],1),minvalue=0,parent=self.win)
        if new_x is None:return
        new_y=simpledialog.askfloat('圖片垂直位置','左上角 Y（PDF 點數）：',
             initialvalue=round(old[1],1),minvalue=0,parent=self.win)
        if new_y is None:return
        width=simpledialog.askfloat('圖片寬度','圖片新寬度（PDF 點數）：',
             initialvalue=round(old[2]-old[0],1),minvalue=1,parent=self.win)
        if width is not None:
            self._execute(lambda:self.session.edit_image(self.page_index,image,
                          x=new_x,y=new_y,width=width))

    def _replace_image(self,image):
        filename=filedialog.askopenfilename(parent=self.win,title='替換選取圖片',
                     filetypes=[('圖片','*.png *.jpg *.jpeg *.bmp *.tif *.tiff')])
        if filename:self._execute(lambda:self.session.edit_image(self.page_index,image,replacement=filename))

    def _delete_image(self,image):
        if messagebox.askyesno('刪除圖片','確定從編輯稿移除這張圖片？',parent=self.win):
            self._execute(lambda:self.session.delete_image(self.page_index,image))

    def insert_page(self):
        position=simpledialog.askinteger('插入空白頁',
            f'插入到第幾頁之前？輸入 {self.session.page_count+1} 可加在最後。',
            initialvalue=self.page_index+2,minvalue=1,maxvalue=self.session.page_count+1,parent=self.win)
        if position is not None:
            self._execute(lambda:self.session.insert_blank_page(position-1),select=position-1)

    def delete_page(self):
        if not messagebox.askyesno('刪除頁面',f'確定刪除第 {self.page_index+1} 頁？',parent=self.win):return
        self._execute(lambda:self.session.delete_page(self.page_index),select=self.page_index)

    def move_page(self,amount):
        target=self.page_index+amount
        if 0<=target<self.session.page_count:
            self._execute(lambda:self.session.move_page(self.page_index,target),select=target)

    def rotate_page(self):
        self._execute(lambda:self.session.rotate_page(self.page_index,90))

    def merge(self):
        filenames=filedialog.askopenfilenames(parent=self.win,title='選擇要合併的 PDF（可多選）',
                     filetypes=[('PDF','*.pdf')])
        if filenames:
            self._execute(lambda:self.advanced.merge_multiple(filenames))

    def split(self):
        start=simpledialog.askinteger('分割 PDF','起始頁碼（含）：',initialvalue=self.page_index+1,
                                     minvalue=1,maxvalue=self.session.page_count,parent=self.win)
        if start is None:return
        last=simpledialog.askinteger('分割 PDF','結束頁碼（含）：',initialvalue=start,
                                     minvalue=start,maxvalue=self.session.page_count,parent=self.win)
        if last is None:return
        base=os.path.splitext(os.path.basename(self.session.source))[0]
        suggested=f'{base}_頁面_{start}-{last}_{datetime.datetime.now():%Y%m%d_%H%M%S}.pdf'
        out=filedialog.asksaveasfilename(parent=self.win,title='另存分割 PDF',
                     initialfile=suggested,defaultextension='.pdf',filetypes=[('PDF','*.pdf')])
        if out:
            try:
                saved=self.session.extract_pages(start-1,last-1,out)
                messagebox.showinfo('分割完成','已另存（不含憑證簽章）：\n'+saved,parent=self.win)
            except Exception as exc: messagebox.showerror('分割失敗',str(exc),parent=self.win)

    def undo(self):
        if self._inline is not None:
            self._cancel_inline()
        if self.session.undo():
            self.selected=[]
            self.refresh_pages()

    def redo(self):
        if self._inline is not None:
            self._cancel_inline()
        if self.session.redo():
            self.selected=[]
            self.refresh_pages()

    def zoom(self,factor):
        self.fit=False
        self.scale=max(.2,min(2.5,self.scale*factor))
        self.render()

    def zoom_fit(self):
        self.fit=True
        self.render()

    def _update_formatbar(self):
        if not hasattr(self,'formatbar'):return
        selected_text=any(v.get('kind') in ('text','annotation') for v in self._selected())
        active=bool(selected_text or self._inline is not None or self.mode in ('text','typed_signature'))
        state = 'normal' if active else 'disabled'
        for child in self.formatbar.winfo_children():
            if child is self.format_hint:
                continue
            try:
                if isinstance(child, ttk.Combobox):
                    child.configure(state='readonly' if active else 'disabled')
                elif not isinstance(child, tk.Label):
                    child.configure(state=state)
            except tk.TclError:
                pass

    def change_font_profile(self,event=None):
        choice=self.format_font.get()
        if choice=='英文簽名':
            self.set_mode('typed_signature')
            self.info.set('已切換文字簽名模式')
            return
        self._format_changed=True
        self.info.set('已切換文字字型：'+choice)
        if self._inline is None and any(v.get('kind')=='text' for v in self._selected()):
            self.apply_selected_format(use_font_size=False)

    def toggle_bold(self):
        self.text_bold=not self.text_bold
        self._format_changed=True
        self.info.set('粗體：'+('已啟用' if self.text_bold else '已關閉'))
        self.apply_selected_format(use_font_size=False)

    def toggle_italic(self):
        self.text_italic=not self.text_italic
        self._format_changed=True
        self.info.set('斜體：'+('已啟用' if self.text_italic else '已關閉'))
        self.apply_selected_format(use_font_size=False)

    def set_align(self, value):
        self.text_align=value
        self._format_changed=True
        self.info.set('文字對齊：'+{'left':'靠左','center':'置中','right':'靠右'}[value])
        self.apply_selected_format(use_font_size=False)

    def _reselect_text_targets(self, targets):
        """Re-locate reformatted text objects by text & position instead of stale index."""
        matched = []
        used = set()
        for txt, old_rect in targets:
            ox = float(old_rect[0])
            ocy = (float(old_rect[1]) + float(old_rect[3])) * 0.5
            best_idx = None
            best_score = None
            for idx, obj in enumerate(self._objects):
                if idx in used or obj.get('kind') != 'text':
                    continue
                otxt = obj.get('text', '')
                r = obj['rect']
                dist = abs(float(r[0]) - ox) + abs((float(r[1]) + float(r[3])) * 0.5 - ocy)
                if otxt == txt:
                    score = (0, dist)
                elif txt and otxt and (txt in otxt or otxt in txt) and dist < 80.0:
                    score = (1, dist)
                elif dist < 24.0:
                    score = (2, dist)
                else:
                    continue
                if best_score is None or score < best_score:
                    best_score = score
                    best_idx = idx
            if best_idx is not None:
                used.add(best_idx)
                matched.append(best_idx)
        self.selected = matched
        self._draw_selection()

    def apply_selected_format(self,use_font_size=True):
        if self._inline is not None:
            self.info.set('格式已設定；在文字編輯框按 Ctrl+Enter 套用。')
            return
        selected=[v for v in self._selected() if v.get('kind')=='text']
        if not selected:return
        try:size=int(self.font_size.get()) if use_font_size else None
        except (ValueError,tk.TclError):size=None
        targets = [(v.get('text', ''), tuple(v['rect'])) for v in selected]
        try:
            self.session.reformat_spans(self.page_index,selected,
                    color=self.current_color if self.text_color_explicit else None,
                    bold=self.text_bold,italic=self.text_italic,
                    align=self.text_align,fontsize=size,font_family=self.format_font.get())
            # Clear stale indices before refresh, then re-match by text & position
            self.selected = []
            self.refresh_pages()
            self._reselect_text_targets(targets)
            self.info.set('已更新所選文字格式；仍可繼續調整，Ctrl+Z 可復原。')
        except Exception as exc:
            messagebox.showerror('格式未更新',str(exc),parent=self.win)

    def pick_color(self):
        picked=colorchooser.askcolor(color=self.current_color,title='文字／標記顏色',parent=self.win)
        if not picked or not picked[1]:return
        self.current_color=picked[1]
        self.text_color_explicit=True
        if getattr(self, '_format_color_btn', None) is not None:
            try:
                im = load_theme_icon('text-color', 18, accent_color=self.current_color)
                if im is not None:
                    ph = ImageTk.PhotoImage(im, master=self.win)
                    self._editor_icons.append(ph)
                    self._format_color_btn.configure(image=ph)
            except tk.TclError:
                pass
        if self.mode=='highlight':self.highlight_color=picked[1]
        annots=[v['xref'] for v in self._selected() if v.get('kind')=='annotation']
        if annots:self._execute(lambda:self.advanced.set_annotation_style(self.page_index,annots,self.current_color))
        elif any(v.get('kind')=='text' for v in self._selected()):
            self.apply_selected_format(use_font_size=False)
        else:
            self._format_changed=True
            self.info.set('已設定文字／標記顏色：'+self.current_color)

    def mark_highlight(self):
        annotations=[v for v in self._selected() if v.get('kind')=='annotation' and v.get('annot_type')=='Highlight']
        if annotations:
            self._execute(lambda:self.session.delete_objects(self.page_index, annotations))
            return
        spans=[v for v in self._selected() if v.get('kind')=='text']
        if spans:
            import pymupdf
            highlights=[v for v in self._objects if v.get('kind')=='annotation' and v.get('annot_type')=='Highlight']
            matched=[]
            for span in spans:
                rect=pymupdf.Rect(span['rect'])
                found=[item for item in highlights if (rect & pymupdf.Rect(item['rect'])).get_area() >= rect.get_area()*.5]
                if not found:
                    matched=[]
                    break
                matched.extend(found)
            if matched:
                unique={v['xref']:v for v in matched}
                self._execute(lambda:self.session.delete_objects(self.page_index,list(unique.values())))
                return
            self._execute(lambda:self.advanced.annotate_text(self.page_index,spans,
                          'highlight',self.highlight_color))
        else:self.info.set('請先選取文字或既有高亮，再按高亮。')

    def _text_markup(self,kind):
        spans=[v for v in self._selected() if v.get('kind')=='text']
        if spans:self._execute(lambda:self.advanced.annotate_text(self.page_index,spans,kind,self.current_color))
        else:self.info.set('請先選取文字，再套用標註。')

    def _make_menu(self, parent, entries):
        """Native hierarchical menus: readable labels, reusable bundled icons.

        A command is a callable, None (separator), or a submenu sequence.
        """
        menu=tk.Menu(parent,tearoff=False,font=(self.font_family,10))
        icon_map={'搜尋／取代':'preview','表單工具':'text','進階處理':'settings',
                  '高亮':'pen','底線':'text','刪除線':'text',
                  '便利貼':'page','核准圖章':'check-mark','矩形':'page',
                  '圓形':'circle-mark','線條':'page','箭頭':'page',
                  '插入空白頁':'page-add','刪除本頁':'trash',
                  '合併 PDF':'merge','分割 PDF':'split',
                  '上移本頁':'up','下移本頁':'down',
                  '旋轉本頁':'rotate','另存未簽編輯稿':'save',
                  '簽署前返回主畫面':'save-all'}
        for label, action in entries:
            if action is None:
                menu.add_separator()
                continue
            key=icon_map.get(label)
            props={'label':label}
            if key:
                photo=ImageTk.PhotoImage(draw_icon(key,15),master=self.win)
                self._editor_icons.append(photo)
                props.update(image=photo,compound='left')
            if isinstance(action,(list,tuple)):
                submenu=self._make_menu(menu,action)
                menu.add_cascade(menu=submenu,**props)
            else:
                menu.add_command(command=action,**props)
        return menu

    def _open_menu(self,entries):
        menu=self._make_menu(self.win,entries)
        try:
            menu.tk_popup(self.win.winfo_pointerx(),self.win.winfo_pointery())
        finally:
            menu.grab_release()

    def open_page_menu(self):
        self._open_menu([
            ('插入空白頁',self.insert_page),
            ('刪除本頁',self.delete_page),
            ('上移本頁',lambda:self.move_page(-1)),
            ('下移本頁',lambda:self.move_page(1)),
            ('旋轉本頁',self.rotate_page),
            ('—',None),
            ('合併 PDF',self.merge),
            ('分割 PDF',self.split)])

    def open_document_menu(self):
        self._open_menu([
            ('搜尋／取代',self.search_text),
            ('表單工具',[
                ('新增文字欄位',lambda:self.set_mode('form_text')),
                ('新增核取方塊',lambda:self.set_mode('form_checkbox')),
                ('列出／填寫現有欄位',self.edit_form_values)]),
            ('進階處理',[
                ('掃描頁 OCR（按需載入）',self.ocr_document),
                ('Office → PDF（LibreOffice）',self.office_convert),
                ('PDF → 文字版 Word',self.export_docx),
                ('PDF 壓縮最佳化另存',self.optimize_pdf),
                ('每頁輸出 PNG 圖片',self.export_png),
                ('AES-256 加密另存',self.encrypt_copy)]),
            ('—',None),
            ('另存未簽編輯稿',self.save_as)])

    def open_annotations_menu(self):
        self._open_menu([
            ('文字標註',[
                ('高亮',self.mark_highlight),
                ('底線',lambda:self._text_markup('underline')),
                ('刪除線',lambda:self._text_markup('strikeout'))]),
            ('審閱註記',[
                ('便利貼',lambda:self.set_mode('note')),
                ('核准圖章',lambda:self.set_mode('stamp'))]),
            ('圖形',[
                ('矩形',lambda:self.set_mode('rect')),
                ('圓形',lambda:self.set_mode('circle')),
                ('線條',lambda:self.set_mode('line')),
                ('箭頭',lambda:self.set_mode('arrow'))]),
            ('—',None),
            ('刪除選取',self.delete_selection)])

    def _create_at_point(self,xy):
        page=self.session.doc[self.page_index]
        x,y=xy
        if self.mode=='note':
            value=simpledialog.askstring('新增便利貼','註解內容：',parent=self.win)
            if value:self._execute(lambda:self.advanced.add_note(self.page_index,x,y,value))
            return
        if self.mode=='stamp':
            value=simpledialog.askstring('新增圖章','圖章文字：',
                initialvalue='已核准',parent=self.win)
            if value:
                rect=(x,y,min(page.rect.width-3,x+130),min(page.rect.height-3,y+40))
                self._execute(lambda:self.advanced.stamp(self.page_index,rect,value,self.current_color))
            return
        if self.mode=='typed_signature':
            value=simpledialog.askstring('文字簽名','輸入簽名姓名（僅可見外觀，仍需憑證正式簽署）：',parent=self.win)
            if value:
                rect=(x,y,min(page.rect.width-3,x+210),min(page.rect.height-3,y+55))
                self._execute(lambda:self.advanced.add_freetext(self.page_index,rect,value,
                     color=self.current_color,size=self.font_size.get(),
                     style='signature' if value.isascii() else 'regular'))

    def search_text(self):
        query=simpledialog.askstring('搜尋 PDF 全文','輸入要搜尋的文字：',parent=self.win)
        if not query:return
        matches=self.advanced.find(query)
        self._search_matches=matches
        if not matches:
            self.info.set('沒有找到：'+query);return
        self.page_index=matches[0][0]
        self.selected=[]
        self.refresh_pages()
        self.canvas.create_rectangle(*self._screen_rect(matches[0][1]),
                outline='#E0562C',width=3,tags='editor-search')
        self.info.set(f'找到 {len(matches)} 處「{query}」。')
        if messagebox.askyesno('搜尋結果',
              f'找到 {len(matches)} 處。\n是否開啟全部取代？（會變更原文字內容，仍可 Ctrl+Z 復原）',parent=self.win):
            text=simpledialog.askstring('全部取代',f'將「{query}」替換成：',parent=self.win)
            if text and messagebox.askyesno('確認取代',
                    f'將 {len(matches)} 處全部替換，確定嗎？',parent=self.win):
                try:
                    count=self.advanced.replace_all(query,text)
                    self.selected=[]
                    self.refresh_pages()
                    self.info.set(f'已取代 {count} 處。Ctrl+Z 可復原。')
                except Exception as exc:messagebox.showerror('取代失敗',str(exc),parent=self.win)

    def open_forms_menu(self):
        self._open_menu([
            ('新增文字欄位',lambda:self.set_mode('form_text')),
            ('新增核取方塊',lambda:self.set_mode('form_checkbox')),
            ('列出／填寫現有欄位',self.edit_form_values)])

    def edit_form_values(self):
        fields=self.advanced.list_forms(self.page_index)
        if not fields:
            messagebox.showinfo('PDF 表單','本頁沒有互動表單欄位。',parent=self.win);return
        names='、'.join(str(v['name']) for v in fields[:12])
        name=simpledialog.askstring('PDF 表單',f'本頁欄位：{names}\n輸入要填寫的欄位名稱：',parent=self.win)
        if not name:return
        matches=[v for v in fields if v['name']==name]
        if len(matches)!=1:
            messagebox.showwarning('欄位名稱','無符合欄位，或欄位名稱重複。',parent=self.win);return
        item=matches[0]
        current=item.get('value') or ''
        value=simpledialog.askstring('填寫欄位',f'{name}：',initialvalue=str(current),parent=self.win)
        if value is None:return
        self._execute(lambda:self.advanced.fill_form(self.page_index,name,
             value.strip().lower() in ('yes','on','true','1','是','勾選') if item['type']=='CheckBox' else value))

    def open_advanced_menu(self):
        self._open_menu([
            ('掃描頁 OCR（按需載入）',self.ocr_document),
            ('Office → PDF（LibreOffice）',self.office_convert),
            ('PDF → 文字版 Word',self.export_docx),
            ('PDF 壓縮最佳化另存',self.optimize_pdf),
            ('每頁輸出 PNG 圖片',self.export_png),
            ('AES-256 加密另存',self.encrypt_copy)])

    def ocr_document(self):
        callback = getattr(self, '_ocr_callback', None)
        if callback is not None:
            return callback()
        from pdf_editor_advanced import bundled_tessdata
        if not bundled_tessdata():
            messagebox.showerror('OCR 無法開始', '缺少繁體中文與英文辨識資料，請重新安裝完整版本。', parent=self.win)
            return
        if not messagebox.askyesno('OCR 確認',
             '將辨識圖片中的繁體中文與英文，並保留原有文字。\n原稿不會被覆寫。確定？',parent=self.win):return
        try:
            amount=self.advanced.ocr_scanned_pages(language='chi_tra+eng')
            self.selected=[]
            self.refresh_pages()
            self.info.set(f'OCR 已處理 {amount} 頁（仍需另存或套用編輯）。')
        except Exception as exc:messagebox.showerror('OCR 無法執行',str(exc),parent=self.win)

    def office_convert(self):
        file=filedialog.askopenfilename(title='選擇 Office 文件',parent=self.win,
              filetypes=[('Office 文件','*.doc *.docx *.ppt *.pptx *.xls *.xlsx *.odt *.ods *.odp')])
        if not file:return
        out=filedialog.asksaveasfilename(title='轉換 Office 為 PDF',parent=self.win,
              defaultextension='.pdf',initialfile=os.path.splitext(os.path.basename(file))[0]+'.pdf',
              filetypes=[('PDF','*.pdf')])
        if not out:return
        try:
            self.advanced.office_to_pdf(file,out)
            messagebox.showinfo('Office 轉 PDF','已轉換：'+out,parent=self.win)
        except Exception as exc:messagebox.showerror('Office 轉換失敗',str(exc),parent=self.win)

    def export_docx(self):
        out=filedialog.asksaveasfilename(title='匯出文字版 DOCX',parent=self.win,
              defaultextension='.docx',filetypes=[('Word','*.docx')])
        if not out:return
        if not messagebox.askyesno('文字版 Word',
              '此功能匯出可編輯文字，不保證 PDF 原版面、表格與圖片位置一致。確定繼續？',parent=self.win):return
        try:
            self.advanced.export_text_docx(out)
            messagebox.showinfo('匯出完成',out,parent=self.win)
        except Exception as exc:messagebox.showerror('Word 匯出失敗',str(exc),parent=self.win)

    def optimize_pdf(self):
        out=filedialog.asksaveasfilename(title='壓縮／最佳化另存 PDF',parent=self.win,
                  defaultextension='.pdf',filetypes=[('PDF','*.pdf')])
        if not out:return
        try:
            self.advanced.save_optimized(out)
            messagebox.showinfo('最佳化完成','已另存 PDF（仍未數位簽署）：'+out,parent=self.win)
        except Exception as exc:messagebox.showerror('最佳化失敗',str(exc),parent=self.win)

    def export_png(self):
        directory=filedialog.askdirectory(title='選擇每頁 PNG 的輸出資料夾',parent=self.win)
        if not directory:return
        dpi=simpledialog.askinteger('輸出圖片','解析度 DPI：',minvalue=72,maxvalue=300,
                                    initialvalue=150,parent=self.win)
        if not dpi:return
        try:
            names=self.advanced.export_pages_png(directory,dpi)
            messagebox.showinfo('匯出完成',f'已輸出 {len(names)} 張 PNG 到：\n'+directory,parent=self.win)
        except Exception as exc:messagebox.showerror('匯出圖片失敗',str(exc),parent=self.win)

    def encrypt_copy(self):
        pw=simpledialog.askstring('加密 PDF','開啟密碼：',show='*',parent=self.win)
        if not pw:return
        owner=simpledialog.askstring('加密 PDF','擁有者密碼（必須不同於開啟密碼）：',show='*',parent=self.win)
        if not owner:return
        if pw==owner:
            messagebox.showwarning('加密設定','開啟密碼與擁有者密碼需不同。',parent=self.win);return
        out=filedialog.asksaveasfilename(title='加密另存未簽署 PDF',parent=self.win,
                  defaultextension='.pdf',filetypes=[('PDF','*.pdf')])
        if not out:return
        try:
            self.advanced.save_encrypted(out,pw,owner)
            messagebox.showinfo('加密成功','已輸出加密 PDF（此副本尚未數位簽署）：'+out,parent=self.win)
        except Exception as exc:messagebox.showerror('加密失敗',str(exc),parent=self.win)

    def save_edited(self):
        if self._save_callback is None:
            return self.save_as()
        if not self.save_for_signing():
            return False
        return self._save_callback()

    def save_for_signing(self):
        """Hand off an unsigned edit via private session cache, not output dir.

        A real certificate signature is only produced by the original main
        window. This prevents the editor from silently producing two outputs.
        """
        if not self.on_saved or not self.work_dir:
            messagebox.showinfo('套用編輯',
                 '這個編輯視窗未連結到 PDFQuickSign 主程式，請使用「另存編輯稿」。',
                 parent=self.win)
            return False
        if self._inline is not None:
            self._apply_inline()
            if self._inline is not None:
                return False
        os.makedirs(self.work_dir, exist_ok=True)
        filename='PDFQuickSign_editor_'+uuid.uuid4().hex+'.pdf'
        target=os.path.join(self.work_dir,filename)
        try:
            self.session.save_as(target)
            opened=self.on_saved(target)
            if opened is False:
                # The main window was unable to import the unsigned edit. It
                # remains in session-private space, never in output_dir.
                raise RuntimeError('主視窗無法載入編輯稿，請檢查 PDF 檔案')
            self._last_saved=target
            self.info.set('已套用編輯並回到簽署工具列；需要時再儲存或執行數位簽章。')
            # Return to signing in the same Form/tab without an extra modal.
            self.close_after_handoff()
            return True
        except Exception as exc:
            messagebox.showerror('套用編輯失敗',str(exc),parent=self.win)
            return False

    def close_after_handoff(self):
        self._close_editor()

    def save_as(self):
        if self._inline is not None:
            if self._apply_inline() == 'break' and self._inline is not None:
                return
        base=os.path.splitext(os.path.basename(self.session.source))[0]
        timestamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        suggestion=f'{base}_編輯稿_非數位簽章_{timestamp}.pdf'
        out=filedialog.asksaveasfilename(parent=self.win,title='另存為未簽署編輯稿',
             initialdir=os.path.dirname(self.session.source),initialfile=suggestion,
             defaultextension='.pdf',filetypes=[('PDF','*.pdf')])
        if not out:return
        try:
            out=self.session.save_as(out)
            self._last_saved=out
            self.info.set('已另存未簽章編輯稿：'+out)
            opened = self.on_saved(out) if self.on_saved else None
            messagebox.showinfo('PDF 編輯稿已儲存',
                '已儲存可編輯 PDF（不是數位簽章）。\n' +
                ('檔案已開啟到 PDFQuickSign 主視窗，請使用個人憑證「簽署 PDF」。'
                 if opened is not False else '無法自動開啟編輯稿；請手動開啟後再執行憑證簽署。'),
                parent=self.win)
        except Exception as exc:
            messagebox.showerror('另存失敗',str(exc),parent=self.win)

    def close(self):
        self._close_requested_save = False
        if self.session.dirty or self._inline is not None:
            choice=messagebox.askyesnocancel('未儲存的 PDF 編輯',
                '是否保存編輯？\n是：套用後選擇儲存位置；否：不儲存；取消：返回編輯。',parent=self.win)
            if choice is None:return False
            if choice:
                self._close_requested_save = True
                return bool(self.save_for_signing())
        if self._inline is not None:self._cancel_inline()
        self._close_editor()
        return True
