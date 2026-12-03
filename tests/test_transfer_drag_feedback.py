import tkinter as tk

import pymupdf

from quick_sign import QuickSign


def test_drag_shows_page_label_and_target_feedback(tmp_path):
    paths = [tmp_path / 'a.pdf', tmp_path / 'b.pdf']
    for path in paths:
        with pymupdf.open() as doc:
            doc.new_page()
            doc.save(path)
    root = tk.Tk()
    root.geometry('1120x680+20+20')
    app = QuickSign(root, dnd_available=False)
    try:
        for path in paths: assert app.add_file(str(path))
        app.open_page_transfer()
        root.update()
        win = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and '跨文件' in w.title())
        body = next(w for w in win.winfo_children() if any(isinstance(c, tk.Listbox) for c in w.winfo_children()))
        left, right = [w for w in body.winfo_children() if isinstance(w, tk.Listbox)]
        left.event_generate('<ButtonPress-1>', x=10, y=8)
        left.event_generate('<B1-Motion>', x=10, y=8, rootx=right.winfo_rootx()+10, rooty=right.winfo_rooty()+8)
        root.update()
        ghost = next(w for w in win.winfo_children() if isinstance(w, tk.Label) and '第 1 頁' in w.cget('text'))
        assert ghost.winfo_manager() == 'place'
        assert right.curselection() == (0,)
        left.event_generate('<ButtonRelease-1>', x=10, y=8, rootx=0, rooty=0)
        win.destroy()
    finally:
        for item in app.files.values(): item['doc'].close()
        root.destroy()
        app.attachment_cache.cleanup()
        app.editor_cache.cleanup()
