#!/usr/bin/env python3
import tkinter as tk
from tkinter import filedialog, messagebox
import config
from config import THEMES, save_cfg
from widgets import PillButton, RoundedCard

class SettingsTab(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.theme_btns = {}
        self.lang_btns = {}
        self.scale_btns = {}
        self._build()

    def _build(self):
        tr = self.app.tr
        tk.Label(self, text=tr("GUI_SETTINGS_HDR", "Interface Settings"), font=("Sans", 12, "bold")).pack(anchor="w", pady=(0, 10))

        self.card_ui = RoundedCard(self, padx=16, pady=14)
        self.card_ui.pack(fill="x", pady=6)
        inn = self.card_ui.inner

        row = tk.Frame(inn); row.pack(fill="x", pady=5)
        tk.Label(row, text=tr("GUI_THEME_LBL", "Visual theme:") + " ", font=("Sans", 10, "bold"), width=22, anchor="w").pack(side="left")
        for th, lbl in (("dark", "🌙  Dark"), ("light", "☀  Light")):
            b = PillButton(row, lbl, lambda t=th: self.set_theme(t), height=32, radius=12, pad_x=12, font=("Sans", 9, "bold"))
            b.pack(side="left", padx=4); self.theme_btns[th] = b

        lrow = tk.Frame(inn); lrow.pack(fill="x", pady=5)
        tk.Label(lrow, text=tr("GUI_LANG_LBL", "Language:") + " ", font=("Sans", 10, "bold"), width=22, anchor="w").pack(side="left")
        for code, name in (("en", "English"), ("es", "Español"), ("pt", "Português")):
            b = PillButton(lrow, name, lambda c=code: self.set_lang(c), height=32, radius=12, pad_x=12, font=("Sans", 9, "bold"))
            b.pack(side="left", padx=4); self.lang_btns[code] = b

        srow = tk.Frame(inn); srow.pack(fill="x", pady=5)
        tk.Label(srow, text=tr("GUI_SCALE_LBL", "Window & Text Size:") + " ", font=("Sans", 10, "bold"), width=22, anchor="w").pack(side="left")
        for sc, sname in (("small", tr("GUI_SCALE_S", "Small")), ("medium", tr("GUI_SCALE_M", "Medium (Default)")), ("large", tr("GUI_SCALE_L", "Large"))):
            b = PillButton(srow, sname, lambda s=sc: self.set_scale(s), height=32, radius=12, pad_x=12, font=("Sans", 9, "bold"))
            b.pack(side="left", padx=4); self.scale_btns[sc] = b

        self.card_port = RoundedCard(self, padx=16, pady=14)
        self.card_port.pack(fill="x", pady=6)
        prow = tk.Frame(self.card_port.inner); prow.pack(fill="x")
        on_t = tr("GUI_BTN_PORT_ON", "Folder sonda-portable-data/ enabled").lstrip("✅✔ ").strip()
        off_t = tr("GUI_BTN_PORT_OFF", "📁 Enable sonda-portable-data/ folder")
        self.btn_port = PillButton(prow, on_t if config.IS_PORTABLE else off_t, self.toggle_portable, height=34, radius=12, pad_x=14, font=("Sans", 9, "bold"))
        self.btn_port.pack(side="left")
        self.lbl_port_chk = tk.Label(prow, text="✔", font=("Sans", 13, "bold"), fg="#22c55e")
        if config.IS_PORTABLE:
            self.lbl_port_chk.pack(side="left", padx=(10, 0))

        self.card_upd = RoundedCard(self, padx=16, pady=14)
        self.card_upd.pack(fill="x", pady=6)
        urow = tk.Frame(self.card_upd.inner); urow.pack(fill="x")
        self.var_auto_upd = tk.BooleanVar(value=self.app.cfg.get("AUTO_UPDATE_CHECK", "false").lower() == "true")
        self.chk_auto_upd = tk.Checkbutton(urow, text=tr("GUI_UPD_AUTO_CHK", "Check for updates on startup"), variable=self.var_auto_upd, command=self.toggle_auto_upd, font=("Sans", 10, "bold"), bd=0, highlightthickness=0, cursor="hand2")
        self.chk_auto_upd.pack(side="left")
        PillButton(urow, "🔄  " + tr("GUI_UPD_MANUAL_BTN", "Check for updates now"), lambda: self.app._check_self_update(manual=True), height=32, radius=12, pad_x=12, font=("Sans", 9, "bold")).pack(side="right")


    def set_theme(self, th):
        self.app.cfg["THEME"] = th; save_cfg(self.app.cfg); self.app.apply_theme(th)

    def set_lang(self, code):
        self.app.cfg["LANG"] = code; save_cfg(self.app.cfg)
        self.refresh_styles()
        messagebox.showinfo("Nexus Sonda", self.app.tr("GUI_LANG_SAVED"))

    def set_scale(self, sc):
        self.app.ui_scale = sc; self.app.cfg["UI_SCALE"] = sc; save_cfg(self.app.cfg)
        self.app._apply_window_geometry(); self.app._scale_fonts(self.app); self.refresh_styles()

    def toggle_auto_upd(self):
        enabled = self.var_auto_upd.get()
        self.app.cfg["AUTO_UPDATE_CHECK"] = "true" if enabled else "false"
        save_cfg(self.app.cfg)
        if enabled:
            messagebox.showinfo(
                "Nexus Sonda — " + self.app.tr("GUI_UPD_AUTO_T", "Automatic Update Check"),
                self.app.tr(
                    "GUI_UPD_AUTO_MSG",
                    "ℹ️ You have enabled startup update checks.\n\nNexus Sonda will only check if a newer release is available on GitHub and will always ask your explicit permission before downloading or modifying any files."
                ).replace("\\n", "\n")
            )

    def toggle_portable(self):
        tr = self.app.tr
        on_t = tr("GUI_BTN_PORT_ON", "Folder sonda-portable-data/ enabled").lstrip("✅✔ ").strip()
        off_t = tr("GUI_BTN_PORT_OFF", "📁 Enable sonda-portable-data/ folder")
        config.set_portable_mode(not config.IS_PORTABLE)
        ext_tip = getattr(self.app.pages.get("extras"), "ext_port_tip", None)
        if config.IS_PORTABLE:
            self.btn_port.set_text(on_t); self.lbl_port_chk.pack(side="left", padx=(10, 0))
            if ext_tip: ext_tip.pack_forget()
        else:
            self.btn_port.set_text(off_t); self.lbl_port_chk.pack_forget()
            if ext_tip and not ext_tip.winfo_ismapped(): ext_tip.pack(fill="x", pady=(10, 4))
        save_cfg(self.app.cfg)
        fl = self.app.pages.get("flash")
        if fl and getattr(fl, "selected_card", None): fl.select_card(fl.selected_card)


    def refresh_styles(self):
        c = THEMES.get(self.app.cfg.get("THEME", "dark"), THEMES["dark"])
        self.configure(bg=c["bg"])
        for card in (self.card_ui, self.card_port, getattr(self, "card_upd", None), getattr(self, "card_dev", None)):
            if card:
                card.set_style(c["bg"], c["card"], c["border"])
                for ch in card.inner.winfo_children():
                    if ch.winfo_class() == "Frame":
                        ch.configure(bg=c["card"])
                        for sub in ch.winfo_children():
                            if sub.winfo_class() == "Label" and sub is not self.lbl_port_chk:
                                sub.configure(bg=c["card"], fg=c["fg"])
                            elif isinstance(sub, PillButton):
                                sub.configure(bg=c["card"]); sub.cv.configure(bg=c["card"])
        for k, b in self.theme_btns.items():
            act = (k == self.app.cfg.get("THEME", "dark"))
            b.set_colors(c["btn"] if act else c["bg"], "#ffffff" if act else c["fg"], c["btn_hover"])
        for k, b in self.lang_btns.items():
            act = (k == self.app.cfg.get("LANG", "en"))
            b.set_colors(c["btn"] if act else c["bg"], "#ffffff" if act else c["fg"], c["btn_hover"])
        for k, b in self.scale_btns.items():
            act = (k == self.app.ui_scale)
            b.set_colors(c["btn"] if act else c["bg"], "#ffffff" if act else c["fg"], c["btn_hover"])
        self.btn_port.set_colors(c["btn"] if config.IS_PORTABLE else c["bg"], "#ffffff" if config.IS_PORTABLE else c["fg"], c["btn_hover"])
        self.lbl_port_chk.configure(bg=c["card"], fg="#22c55e")
        if hasattr(self, "chk_auto_upd"): self.chk_auto_upd.configure(bg=c["card"], fg=c["fg"], selectcolor=c["bg"], activebackground=c["card"], activeforeground=c["fg"])

