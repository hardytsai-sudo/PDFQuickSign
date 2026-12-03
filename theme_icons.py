"""Colorful Fluent / Office 365 style vector toolbar icons for PDFQuickSign."""
from functools import lru_cache
from pathlib import Path
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter
from fluent_icons import fluent_icon


ROOT = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
ICON_DIR = ROOT / "assets" / "icons_transparent"

ALIASES = {
    "pdf": "open_pdf",
    "folder": "open_pdf",
    "prev": "previous",
    "next": "next",
    "pen": "signature",
    "seal": "certificate",
    "folder-audit": "verify",
    "editor": "text_edit",
    "zoom-in": "zoom_in",
    "zoom-out": "zoom_out",
    "save": "save",
    "mail": "send",
    "settings": "settings",
    "stamp": "circle",
    "check-mark": "check",
    "cross-mark": "cross",
}


def _hex_rgba(color: str, alpha: int = 255):
    c = str(color or "#E03E3E").lstrip("#")
    if len(c) != 6:
        c = "E03E3E"
    try:
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha)
    except ValueError:
        return (224, 62, 62, alpha)


@lru_cache(maxsize=256)
def draw_colorful_icon(name: str, side: int = 20, accent_color: str | None = None) -> Image.Image | None:
    """Render a crisp 4x-supersampled colorful Fluent-style RGBA icon."""
    side = max(12, int(side))
    S = side * 4
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def p(x, y):
        return (round(x * S / 24.0), round(y * S / 24.0))

    def box(x0, y0, x1, y1):
        return (round(x0 * S / 24.0), round(y0 * S / 24.0),
                round(x1 * S / 24.0), round(y1 * S / 24.0))

    def r(v):
        return max(1, round(v * S / 24.0))

    if name in ("pdf", "folder-open", "folder"):
        # Golden yellow open folder
        d.rounded_rectangle(box(2, 5, 21, 19), radius=r(2.2), fill="#D99400")
        d.polygon([p(2, 6.5), p(9.5, 6.5), p(11.5, 9), p(2, 9)], fill="#D99400")
        d.rounded_rectangle(box(3.5, 8, 20.5, 19), radius=r(1.5), fill="#FFF6D6")
        d.polygon([p(2, 10.5), p(22, 10.5), p(20.5, 19.5), p(3.5, 19.5)], fill="#F7C948")
        d.line([p(2.5, 10.5), p(21.5, 10.5)], fill="#FFE484", width=r(1.0))
    elif name in ("save", "save-options"):
        # Modern blue floppy disk (with dropdown arrow for save-options)
        d.rounded_rectangle(box(3, 3, 19.5 if name == "save-options" else 21, 21),
                            radius=r(2.4), fill="#2E74C8")
        d.rounded_rectangle(box(6.5, 3, 15.5 if name == "save-options" else 16.5, 9.5),
                            radius=r(1.0), fill="#EBF4FF")
        d.rectangle(box(12.2 if name == "save-options" else 13.0, 4.2,
                        14.2 if name == "save-options" else 15.0, 8.2), fill="#2E74C8")
        d.rounded_rectangle(box(6, 13, 16.5 if name == "save-options" else 18, 20),
                            radius=r(1.2), fill="#DCEBFF")
        d.line([p(8, 15.5), p(14.5 if name == "save-options" else 16, 15.5)],
               fill="#7FA9DC", width=r(1.2))
        d.line([p(8, 17.8), p(13.5 if name == "save-options" else 15, 17.8)],
               fill="#7FA9DC", width=r(1.2))
        if name == "save-options":
            d.polygon([p(18.5, 15.2), p(23.2, 15.2), p(20.85, 19.0)], fill="#1E4E8C")
    elif name == "seal":
        # Emerald green shield + white checkmark + gold ribbon seal
        shield = [p(11, 2.2), p(19, 5.2), p(18.6, 12.2), p(15.6, 17.6),
                  p(11, 20.8), p(6.4, 17.6), p(3.4, 12.2), p(3, 5.2)]
        d.polygon(shield, fill="#22A06B", outline="#157A50")
        d.line([p(7.2, 11.4), p(10.0, 14.3), p(15.2, 8.4)],
               fill="#FFFFFF", width=r(2.3), joint="curve")
        # Gold ribbon badge at bottom-right
        d.polygon([p(15.8, 16.5), p(14.4, 22.2), p(16.8, 21.0), p(18.2, 22.5), p(18.8, 16.5)],
                  fill="#E09B1F")
        d.ellipse(box(13.5, 12.2, 21.2, 19.9), fill="#F6C343", outline="#C9820B", width=r(0.9))
        d.ellipse(box(15.2, 13.9, 19.5, 18.2), fill="#FFE58F")
    elif name in ("preview-eye", "eye"):
        # Sky blue eye
        d.chord(box(1.5, 5.0, 22.5, 19.0), 180, 360, fill="#3D90E3")
        d.chord(box(1.5, 5.0, 22.5, 19.0), 0, 180, fill="#2574C7")
        d.ellipse(box(5.5, 6.8, 18.5, 17.2), fill="#EBF6FF")
        d.ellipse(box(8.0, 8.0, 16.0, 16.0), fill="#2B7AD0")
        d.ellipse(box(10.0, 10.0, 14.0, 14.0), fill="#133B6E")
        d.ellipse(box(10.5, 9.6, 12.2, 11.3), fill="#FFFFFF")
    elif name in ("zoom-in", "zoom-out", "search"):
        # Blue magnifying glass with optional + or -
        d.line([p(14.5, 14.5), p(20.8, 20.8)], fill="#245EA8", width=r(3.0))
        d.ellipse(box(3.0, 3.0, 16.5, 16.5), fill="#E3F2FF", outline="#2E74C8", width=r(2.2))
        if name == "zoom-in":
            d.line([p(6.8, 9.75), p(12.7, 9.75)], fill="#1E5CA8", width=r(2.0))
            d.line([p(9.75, 6.8), p(9.75, 12.7)], fill="#1E5CA8", width=r(2.0))
        elif name == "zoom-out":
            d.line([p(6.8, 9.75), p(12.7, 9.75)], fill="#1E5CA8", width=r(2.0))
    elif name == "more":
        # Slate blue rounded pill with 3 horizontal dots
        d.rounded_rectangle(box(2.5, 4.0, 21.5, 20.0), radius=r(4.0),
                            fill="#DCE8F5", outline="#B5CBE2", width=r(1.0))
        for cx in (7.0, 12.0, 17.0):
            d.ellipse(box(cx - 1.6, 10.4, cx + 1.6, 13.6), fill="#335375")
    elif name in ("fit", "fit-window"):
        # Teal four-corner fullscreen expand frame
        d.rounded_rectangle(box(6.8, 6.8, 17.2, 17.2), radius=r(2.0), fill="#35B3A6")
        w = r(2.2)
        c = "#147E73"
        # Top-left
        d.line([p(3.2, 8.2), p(3.2, 3.2), p(8.2, 3.2)], fill=c, width=w, joint="curve")
        # Top-right
        d.line([p(15.8, 3.2), p(20.8, 3.2), p(20.8, 8.2)], fill=c, width=w, joint="curve")
        # Bottom-left
        d.line([p(3.2, 15.8), p(3.2, 20.8), p(8.2, 20.8)], fill=c, width=w, joint="curve")
        # Bottom-right
        d.line([p(15.8, 20.8), p(20.8, 20.8), p(20.8, 15.8)], fill=c, width=w, joint="curve")
    elif name == "highlight":
        # Bright yellow highlighter marker pen + yellow highlight stripe
        d.rounded_rectangle(box(3.0, 18.8, 21.0, 21.8), radius=r(1.2), fill="#FFE047")
        d.polygon([p(7.5, 12.5), p(15.8, 4.2), p(19.8, 8.2), p(11.5, 16.5)],
                  fill="#F7D131", outline="#C99A00")
        d.polygon([p(5.2, 15.5), p(7.5, 12.5), p(11.5, 16.5), p(8.5, 18.8)],
                  fill="#3B4D61")
        d.polygon([p(3.5, 18.8), p(5.2, 15.5), p(8.5, 18.8)], fill="#FFE047")
    elif name in ("comment", "note", "chat"):
        # Warm orange speech bubble note
        d.rounded_rectangle(box(2.8, 3.2, 21.2, 16.8), radius=r(3.2), fill="#F5A142")
        d.polygon([p(6.5, 16.2), p(5.5, 21.2), p(11.2, 16.2)], fill="#E08524")
        d.line([p(6.5, 8.0), p(17.5, 8.0)], fill="#FFF6E8", width=r(1.8))
        d.line([p(6.5, 12.0), p(14.5, 12.0)], fill="#FFF6E8", width=r(1.8))
    elif name == "form":
        # Indigo blue checkbox form list
        d.rounded_rectangle(box(3.5, 2.5, 20.5, 21.5), radius=r(2.6), fill="#526CE6")
        # Checkmark 1
        d.line([p(6.2, 7.6), p(7.6, 9.0), p(10.0, 6.2)], fill="#FFFFFF", width=r(1.6), joint="curve")
        d.line([p(11.8, 7.8), p(17.8, 7.8)], fill="#DCE4FF", width=r(1.6))
        # Checkmark 2
        d.line([p(6.2, 12.6), p(7.6, 14.0), p(10.0, 11.2)], fill="#FFFFFF", width=r(1.6), joint="curve")
        d.line([p(11.8, 12.8), p(17.8, 12.8)], fill="#DCE4FF", width=r(1.6))
        # Box 3
        d.rounded_rectangle(box(6.2, 16.2, 9.4, 19.2), radius=r(0.6), fill="#C5D2FF")
        d.line([p(11.8, 17.7), p(16.8, 17.7)], fill="#DCE4FF", width=r(1.6))
    elif name in ("advanced", "toolbox"):
        # Steel blue wrench + warm orange toolbox
        d.line([p(5.2, 18.8), p(15.2, 8.8)], fill="#5A7696", width=r(3.0))
        d.pieslice(box(12.5, 2.5, 21.0, 11.0), 45, 315, fill="#5A7696")
        d.ellipse(box(15.3, 5.3, 18.2, 8.2), fill="#EBF2FA")
        # Small orange toolbox at bottom-right
        d.rounded_rectangle(box(11.2, 13.5, 21.2, 20.8), radius=r(1.8), fill="#E8832A")
        d.line([p(14.0, 13.5), p(14.0, 11.6), p(18.4, 11.6), p(18.4, 13.5)],
               fill="#C46414", width=r(1.5))
        d.line([p(11.5, 16.5), p(20.8, 16.5)], fill="#FFD1A3", width=r(1.1))
    elif name == "apply-edit":
        # Vibrant green circle with white checkmark
        d.ellipse(box(2.2, 2.2, 21.8, 21.8), fill="#22A06B", outline="#157A50", width=r(1.0))
        d.line([p(6.8, 12.2), p(10.5, 16.0), p(17.4, 8.4)],
               fill="#FFFFFF", width=r(2.5), joint="curve")
    elif name == "align-left":
        c = "#2E74C8"
        w = r(2.2)
        d.line([p(3.2, 5.5), p(20.8, 5.5)], fill=c, width=w)
        d.line([p(3.2, 10.0), p(14.5, 10.0)], fill=c, width=w)
        d.line([p(3.2, 14.5), p(19.0, 14.5)], fill=c, width=w)
        d.line([p(3.2, 19.0), p(12.5, 19.0)], fill=c, width=w)
    elif name == "align-center":
        c = "#2E74C8"
        w = r(2.2)
        d.line([p(3.2, 5.5), p(20.8, 5.5)], fill=c, width=w)
        d.line([p(6.2, 10.0), p(17.8, 10.0)], fill=c, width=w)
        d.line([p(4.2, 14.5), p(19.8, 14.5)], fill=c, width=w)
        d.line([p(7.2, 19.0), p(16.8, 19.0)], fill=c, width=w)
    elif name == "align-right":
        c = "#2E74C8"
        w = r(2.2)
        d.line([p(3.2, 5.5), p(20.8, 5.5)], fill=c, width=w)
        d.line([p(9.5, 10.0), p(20.8, 10.0)], fill=c, width=w)
        d.line([p(5.0, 14.5), p(20.8, 14.5)], fill=c, width=w)
        d.line([p(11.5, 19.0), p(20.8, 19.0)], fill=c, width=w)
    elif name == "text-color":
        # Bold dark A + dynamic color bar underneath
        ink = "#25374B"
        bar_col = _hex_rgba(accent_color or "#E03E3E")
        d.line([p(6.2, 16.0), p(12.0, 3.5), p(17.8, 16.0)],
               fill=ink, width=r(2.5), joint="curve")
        d.line([p(8.2, 12.2), p(15.8, 12.2)], fill=ink, width=r(2.0))
        d.rounded_rectangle(box(3.5, 18.2, 20.5, 21.8), radius=r(1.2), fill=bar_col)
    elif name == "pen":
        # Signature pen in cobalt blue
        d.polygon([p(4.0, 19.8), p(6.0, 14.2), p(15.8, 4.4), p(19.6, 8.2), p(9.8, 18.0)],
                  fill="#2E74C8", outline="#1B4E8C")
        d.polygon([p(4.0, 19.8), p(6.0, 14.2), p(9.8, 18.0)], fill="#66A8F0")
        d.line([p(13.8, 6.4), p(17.6, 10.2)], fill="#D6EAFF", width=r(1.5))
    elif name == "editor":
        # Blue page with warm orange pencil
        d.rounded_rectangle(box(3.2, 3.0, 16.2, 20.5), radius=r(1.8),
                            fill="#E3F0FF", outline="#2E74C8", width=r(1.6))
        d.line([p(6.0, 8.0), p(13.2, 8.0)], fill="#689DD9", width=r(1.5))
        d.line([p(6.0, 11.5), p(11.2, 11.5)], fill="#689DD9", width=r(1.5))
        d.polygon([p(10.5, 19.8), p(12.0, 15.2), p(18.2, 9.0), p(21.2, 12.0), p(15.0, 18.2)],
                  fill="#F2994A", outline="#C26A1B")
    elif name == "page":
        # Layered document pages in blue
        d.rounded_rectangle(box(7.2, 2.6, 19.8, 18.4), radius=r(1.8),
                            fill="#B8D8FA", outline="#3D7EC7", width=r(1.4))
        d.rounded_rectangle(box(4.2, 5.4, 16.8, 21.2), radius=r(1.8),
                            fill="#F2F8FF", outline="#2E74C8", width=r(1.6))
        d.line([p(7.0, 10.0), p(14.0, 10.0)], fill="#5B95D6", width=r(1.5))
        d.line([p(7.0, 13.4), p(14.0, 13.4)], fill="#5B95D6", width=r(1.5))
        d.line([p(7.0, 16.8), p(11.8, 16.8)], fill="#5B95D6", width=r(1.5))
    elif name == "merge":
        # Two overlapping pages with teal merge arrow
        d.rounded_rectangle(box(3.0, 3.5, 13.5, 16.0), radius=r(1.6),
                            fill="#D6E9FF", outline="#2E74C8", width=r(1.5))
        d.rounded_rectangle(box(10.5, 8.0, 21.0, 20.5), radius=r(1.6),
                            fill="#D2F3EC", outline="#159A8C", width=r(1.5))
        d.line([p(8.0, 12.0), p(16.0, 12.0)], fill="#157E73", width=r(2.0))
        d.polygon([p(14.5, 9.5), p(18.0, 12.0), p(14.5, 14.5)], fill="#157E73")
    elif name == "pointer":
        # Crisp cursor arrow
        d.polygon([p(5.5, 3.0), p(5.5, 18.8), p(9.6, 14.8), p(12.6, 20.8),
                   p(15.2, 19.6), p(12.2, 13.6), p(17.8, 13.6)],
                  fill="#2C5282", outline="#FFFFFF")
    elif name == "text":
        # Indigo bold T
        d.line([p(5.0, 5.2), p(19.0, 5.2)], fill="#2B579A", width=r(2.8))
        d.line([p(12.0, 5.2), p(12.0, 19.5)], fill="#2B579A", width=r(2.8))
        d.line([p(8.8, 19.5), p(15.2, 19.5)], fill="#2B579A", width=r(2.2))
    elif name == "image":
        # Colorful landscape picture icon
        d.rounded_rectangle(box(2.8, 4.0, 21.2, 19.8), radius=r(2.2),
                            fill="#D9EEFF", outline="#2E74C8", width=r(1.6))
        d.ellipse(box(6.0, 6.8, 9.6, 10.4), fill="#F4B400")
        d.polygon([p(4.0, 18.8), p(9.8, 12.0), p(14.2, 16.5), p(16.8, 13.5), p(20.0, 18.8)],
                  fill="#22A06B")
    elif name == "trash":
        # Coral red trash bin
        d.line([p(4.5, 6.5), p(19.5, 6.5)], fill="#D94A4A", width=r(2.0))
        d.line([p(9.2, 4.0), p(14.8, 4.0)], fill="#D94A4A", width=r(2.0))
        d.rounded_rectangle(box(6.2, 7.5, 17.8, 20.5), radius=r(1.8), fill="#F26B6B", outline="#C53030", width=r(1.3))
        d.line([p(10.0, 10.5), p(10.0, 17.5)], fill="#FFFFFF", width=r(1.5))
        d.line([p(14.0, 10.5), p(14.0, 17.5)], fill="#FFFFFF", width=r(1.5))
    elif name in ("undo", "redo"):
        # Clean blue curved undo/redo arrow
        c = "#2E74C8"
        if name == "undo":
            d.arc(box(6.5, 7.2, 19.5, 19.2), 260, 90, fill=c, width=r(2.4))
            d.line([p(6.5, 8.2), p(13.0, 8.2)], fill=c, width=r(2.4))
            d.polygon([p(3.5, 8.2), p(8.8, 4.2), p(8.8, 12.2)], fill=c)
        else:
            d.arc(box(4.5, 7.2, 17.5, 19.2), 90, 280, fill=c, width=r(2.4))
            d.line([p(11.0, 8.2), p(17.5, 8.2)], fill=c, width=r(2.4))
            d.polygon([p(20.5, 8.2), p(15.2, 4.2), p(15.2, 12.2)], fill=c)
    elif name == "stamp":
        # Crimson round seal stamp
        d.ellipse(box(3.0, 3.0, 21.0, 21.0), fill="#FDE8E8", outline="#D64550", width=r(2.2))
        d.ellipse(box(6.2, 6.2, 17.8, 17.8), outline="#D64550", width=r(1.3))
        d.line([p(8.5, 12.0), p(15.5, 12.0)], fill="#C53030", width=r(1.8))
    elif name == "check-mark":
        d.line([p(4.2, 12.6), p(9.6, 18.2), p(19.8, 6.2)],
               fill="#1FA36B", width=r(2.8), joint="curve")
    elif name in ("cross-mark", "dismiss"):
        d.line([p(5.8, 5.8), p(18.2, 18.2)], fill="#D94A4A", width=r(2.6))
        d.line([p(18.2, 5.8), p(5.8, 18.2)], fill="#D94A4A", width=r(2.6))
    elif name == "prev":
        d.line([p(15.0, 4.5), p(7.5, 12.0), p(15.0, 19.5)],
               fill="#2E74C8", width=r(2.6), joint="curve")
    elif name == "compare":
        # Side-by-side split view comparison icon
        d.rounded_rectangle(box(2.5, 4.0, 10.8, 20.0), radius=r(1.6),
                            fill="#D6E9FF", outline="#2E74C8", width=r(1.5))
        d.rounded_rectangle(box(13.2, 4.0, 21.5, 20.0), radius=r(1.6),
                            fill="#D2F3EC", outline="#159A8C", width=r(1.5))
        d.line([p(4.8, 8.5), p(8.5, 8.5)], fill="#2E74C8", width=r(1.4))
        d.line([p(4.8, 12.0), p(8.5, 12.0)], fill="#2E74C8", width=r(1.4))
        d.line([p(15.5, 8.5), p(19.2, 8.5)], fill="#159A8C", width=r(1.4))
        d.line([p(15.5, 12.0), p(19.2, 12.0)], fill="#159A8C", width=r(1.4))
    elif name == "folder-audit":
        # Golden folder with emerald checkmark badge for SignatureAudit
        d.rounded_rectangle(box(2, 5, 19.5, 18.5), radius=r(2.0), fill="#D99400")
        d.polygon([p(2, 6.5), p(9.0, 6.5), p(11.0, 9), p(2, 9)], fill="#D99400")
        d.polygon([p(2, 10.2), p(20.5, 10.2), p(19.2, 18.5), p(3.2, 18.5)], fill="#F7C948")
        d.ellipse(box(12.2, 12.2, 22.0, 22.0), fill="#22A06B", outline="#FFFFFF", width=r(1.1))
        d.line([p(14.8, 17.2), p(16.6, 19.0), p(19.8, 15.2)], fill="#FFFFFF", width=r(1.8), joint="curve")
    elif name == "translate":
        # Two overlapping language cards (A / 文) in blue & teal
        d.rounded_rectangle(box(2.5, 3, 14.5, 14.5), radius=r(2.2), fill="#DCEBFF", outline="#2E74C8", width=r(1.5))
        d.line([p(5.5, 11.5), p(8.5, 5.2), p(11.5, 11.5)], fill="#173754", width=r(1.7))
        d.line([p(6.6, 9.4), p(10.4, 9.4)], fill="#173754", width=r(1.4))
        d.rounded_rectangle(box(9.5, 9.5, 21.5, 21), radius=r(2.2), fill="#D9F4EC", outline="#1B8B6B", width=r(1.5))
        d.line([p(12.2, 13.2), p(18.8, 13.2)], fill="#15634D", width=r(1.5))
        d.line([p(15.5, 11.5), p(15.5, 13.2)], fill="#15634D", width=r(1.5))
        d.line([p(13.2, 13.5), p(17.8, 18.8)], fill="#15634D", width=r(1.5))
        d.line([p(17.8, 13.5), p(13.2, 18.8)], fill="#15634D", width=r(1.5))
    elif name == "office-doc":
        # Colorful Office document page (blue header + orange/green bars)
        d.rounded_rectangle(box(4, 2.5, 20, 21.5), radius=r(2.2), fill="#FFFFFF", outline="#2E74C8", width=r(1.6))
        d.rounded_rectangle(box(4, 2.5, 20, 7.8), radius=r(2.0), fill="#2E74C8", outline="#2E74C8", width=r(1.0))
        d.line([p(7, 11.2), p(17, 11.2)], fill="#D9532F", width=r(2.0))
        d.line([p(7, 14.8), p(17, 14.8)], fill="#217346", width=r(2.0))
        d.line([p(7, 18.2), p(13.5, 18.2)], fill="#2E74C8", width=r(1.8))
    elif name == "batch-ocr":
        # Stacked pages + OCR scan line
        d.rounded_rectangle(box(6.5, 2.5, 20.5, 17.5), radius=r(1.8), fill="#E8F1FC", outline="#6E99CC", width=r(1.4))
        d.rounded_rectangle(box(3.5, 5.5, 17.5, 21), radius=r(1.8), fill="#FFFFFF", outline="#2E74C8", width=r(1.6))
        d.line([p(6.5, 10), p(14.5, 10)], fill="#7B97B8", width=r(1.4))
        d.line([p(6.5, 16.5), p(12.5, 16.5)], fill="#7B97B8", width=r(1.4))
        d.line([p(2.2, 13.2), p(19, 13.2)], fill="#E06D2B", width=r(2.0))
    elif name == "sig-manage":
        # Document + shield badge for SignatureManagement
        d.rounded_rectangle(box(3.5, 2.5, 16.5, 20.5), radius=r(1.8), fill="#FFFFFF", outline="#2E74C8", width=r(1.5))
        d.line([p(6.5, 7.5), p(13.5, 7.5)], fill="#7B97B8", width=r(1.5))
        d.line([p(6.5, 11), p(12, 11)], fill="#7B97B8", width=r(1.5))
        d.polygon([p(16, 10.5), p(21, 12.2), p(20.2, 18.2), p(16, 21.5), p(11.8, 18.2), p(11, 12.2)],
                  fill="#D9F4EC", outline="#1B8B6B", width=r(1.6))
        d.line([p(13.8, 16), p(15.5, 17.8), p(18.5, 14.2)], fill="#15634D", width=r(1.8))
    elif name == "plugin":
        # Puzzle / extension piece in indigo-blue
        d.rounded_rectangle(box(4.0, 5.5, 18.5, 20.0), radius=r(2.2), fill="#526CE6")
        d.ellipse(box(9.0, 2.5, 13.5, 7.0), fill="#526CE6")
        d.ellipse(box(16.5, 10.5, 21.0, 15.0), fill="#526CE6")
        d.ellipse(box(9.2, 11.2, 13.2, 15.2), fill="#DCE4FF")
    elif name == "next":
        d.line([p(9.0, 4.5), p(16.5, 12.0), p(9.0, 19.5)],
               fill="#2E74C8", width=r(2.6), joint="curve")
    else:
        return None

    return img.resize((side, side), Image.Resampling.LANCZOS)


@lru_cache(maxsize=96)
def _load(key: str, side: int) -> Image.Image | None:
    path = ICON_DIR / f"{key}.png"
    if not path.is_file():
        return None
    with Image.open(path) as source:
        icon = source.convert("RGBA")

    alpha = icon.getchannel("A").point(lambda value: 0 if value < 64 else value)
    icon.putalpha(alpha)
    bounds = alpha.getbbox()
    if bounds is None:
        return None
    icon = icon.crop(bounds)
    target = max(1, int(side))
    inset = max(1, round(target * 0.04))
    usable = max(1, target - inset * 2)
    icon.thumbnail((usable, usable), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (target, target), (0, 0, 0, 0))
    canvas.alpha_composite(icon, ((target - icon.width) // 2, (target - icon.height) // 2))

    canvas_alpha = canvas.getchannel("A")
    expanded = canvas_alpha.filter(ImageFilter.MaxFilter(3))
    halo_alpha = ImageChops.subtract(expanded, canvas_alpha).point(
        lambda value: round(value * 0.82)
    )
    halo = Image.new("RGBA", canvas.size, (246, 251, 255, 0))
    halo.putalpha(halo_alpha)
    halo.alpha_composite(canvas)
    return halo


def load_theme_icon(name: str, side: int, accent_color: str | None = None) -> Image.Image | None:
    # Prefer our unified colorful Fluent-style vector set first so icons
    # match their button labels without clashes or monochrome fallback drift.
    colorful = draw_colorful_icon(name, int(side), accent_color=accent_color)
    if colorful is not None:
        return colorful.copy()
    fluent = {'translate': 'translate', 'chat': 'chat'}.get(name)
    if fluent:
        icon = fluent_icon(fluent, int(side))
        if icon is not None:
            return icon.copy()
    key = ALIASES.get(name)
    if key is None:
        return None
    image = _load(key, int(side))
    return image.copy() if image is not None else None
