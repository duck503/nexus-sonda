#!/usr/bin/env python3
import tkinter as tk

try:
    from config import px
except ImportError:  # sin config (tests aislados): sin compensacion
    def px(value, cfg=None, hwnd=None):
        return max(1, int(round(float(value))))

def _draw_round_rect(cv, x1, y1, x2, y2, r, fill, outline=""):
    r = max(2, min(r, (x2 - x1) // 2, (y2 - y1) // 2))
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return cv.create_polygon(pts, smooth=True, fill=fill, outline=outline)

class PillButton(tk.Frame):
    def __init__(self, parent, text, cmd, bg="#2563eb", fg="#ffffff", hover="#1d4ed8",
                 pad_x=16, height=36, radius=14, font=("Sans", 10, "bold")):
        super().__init__(parent, bg=parent["bg"])
        pad_x, height, radius = px(pad_x), px(height), px(radius)   # compensacion DPI (Windows)
        self.text = text
        self.cmd = cmd
        self.pad_x = pad_x
        self.h = height
        self.r = radius
        self.font = font
        self._base_font = font
        self.state = {"enabled": True, "bg": bg, "fg": fg, "hover": hover}
        self.cv = tk.Canvas(self, height=height, bd=0, highlightthickness=0, bg=parent["bg"], cursor="hand2")
        self.cv.pack(fill="x")
        self.cv.configure(width=self._min_width(text))
        self.cv.bind("<Configure>", lambda e: self.draw())
        self.cv.bind("<Enter>", lambda e: self.state["enabled"] and self.draw(self.state["hover"]))
        self.cv.bind("<Leave>", lambda e: self.draw())
        self.cv.bind("<Button-1>", lambda e: self.state["enabled"] and self.cmd and self.cmd())
        self.draw()

    def _min_width(self, text):
        return max(px(115), px(len(text) * 8) + self.pad_x * 2)

    def draw(self, fill_c=None):
        self.cv.delete("all")
        w = self.cv.winfo_width() if self.cv.winfo_width() > 10 else self.cv.winfo_reqwidth()
        c0 = "#475569" if not self.state["enabled"] else (fill_c or self.state["bg"])
        tc = "#94a3b8" if not self.state["enabled"] else self.state["fg"]
        _draw_round_rect(self.cv, 1, 1, w - 1, self.h - 1, self.r, fill=c0)
        self.cv.create_text(w // 2, self.h // 2, text=self.text, fill=tc, font=self.font)

    def set_colors(self, bg, fg, hover):
        self.state.update({"bg": bg, "fg": fg, "hover": hover})
        self.draw()

    def set_enabled(self, en: bool):
        self.state["enabled"] = en
        self.cv.configure(cursor="hand2" if en else "arrow")
        self.draw()

    def set_text(self, tx: str):
        self.text = tx
        self.cv.configure(width=self._min_width(tx))
        self.draw()

class RoundedProgress(tk.Canvas):
    def __init__(self, parent, variable: tk.DoubleVar, height=12, fill="#10b981", trough="#0b1120"):
        height = px(height)
        super().__init__(parent, height=height, bd=0, highlightthickness=0, bg=parent["bg"])
        self.var = variable
        self.h = height
        self.fill_c = fill
        self.trough_c = trough
        self.var.trace_add("write", lambda *_: self.draw())
        self.bind("<Configure>", lambda e: self.draw())

    def set_theme(self, bg, trough, fill="#10b981"):
        self.configure(bg=bg)
        self.trough_c = trough
        self.fill_c = fill
        self.draw()

    def draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w < 10:
            return
        r = self.h // 2
        _draw_round_rect(self, 0, 0, w, self.h, r, fill=self.trough_c)
        pct = max(0.0, min(100.0, float(self.var.get() or 0)))
        fw = int((w * pct) / 100.0)
        if fw > 4:
            _draw_round_rect(self, 0, 0, max(self.h, fw), self.h, r, fill=self.fill_c)

class RoundedCard(tk.Frame):
    def __init__(self, parent, bg="#1e293b", border="#334155", radius=14, padx=14, pady=10, cursor=""):
        super().__init__(parent, bg=parent["bg"], cursor=cursor)
        radius, padx, pady = px(radius), px(padx), px(pady)
        self.card_bg = bg
        self.border_c = border
        self.r = radius
        self.bg_cv = tk.Canvas(self, bd=0, highlightthickness=0, bg=parent["bg"])
        self.bg_cv.place(x=0, y=0, relwidth=1, relheight=1)
        self.inner = tk.Frame(self, bg=bg)
        self.inner.pack(fill="both", expand=True, padx=padx, pady=pady)
        self.bind("<Configure>", lambda e: self._redraw())

    def set_style(self, parent_bg, bg, border):
        self.configure(bg=parent_bg)
        self.bg_cv.configure(bg=parent_bg)
        self.card_bg = bg
        self.border_c = border
        self.inner.configure(bg=bg)
        self._redraw()

    def _redraw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10 or h < 10:
            return
        self.bg_cv.delete("all")
        _draw_round_rect(self.bg_cv, 0, 0, w, h, self.r, fill=self.border_c)
        _draw_round_rect(self.bg_cv, 2, 2, w - 2, h - 2, max(2, self.r - 2), fill=self.card_bg)


def make_pill_btn(parent, text, cmd, bg="#2563eb", fg="#ffffff", hover="#1d4ed8",
                  pad_x=16, pad_y=8, font=("Sans", 10, "bold")):
    """Fabrica unica de PillButton (pad_y se acepta por compatibilidad y se ignora)."""
    return PillButton(parent, text, cmd, bg=bg, fg=fg, hover=hover, pad_x=pad_x, font=font)
