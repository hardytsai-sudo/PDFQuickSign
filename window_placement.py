"""Place application-owned windows relative to the main window."""
import os


def center_child_window(window, parent, width, height):
    parent.update_idletasks()
    left = top = 0
    screen_width, screen_height = window.winfo_screenwidth(), window.winfo_screenheight()
    if os.name == 'nt':
        try:
            import ctypes
            get = ctypes.windll.user32.GetSystemMetrics
            left, top, screen_width, screen_height = (get(i) for i in (76, 77, 78, 79))
        except (AttributeError, OSError):
            pass
    width, height = min(width, screen_width), min(height, screen_height)
    x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
    x = max(left, min(x, left + screen_width - width))
    y = max(top, min(y, top + screen_height - height))
    window.geometry(f'{width}x{height}{x:+d}{y:+d}')
