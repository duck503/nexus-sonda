#!/usr/bin/env python3
import json, os, subprocess, tkinter as tk
from tkinter import ttk, filedialog, messagebox
import config
import icon_sizes
from config import *
from widgets import PillButton, make_pill_btn
from tab_flash import FlashTab
from tab_extras import ExtrasTab
from tab_settings import SettingsTab


# Interface sizes. On Windows every level looked one step bigger than on Linux, so
# Windows uses a shifted scale: Small = smaller than before, Medium = the previous Small,
# Large = the previous Medium.
_LIN_MULT = {"small": 1.0, "medium": 1.15, "large": 1.3}
_WIN_MULT = {"small": 0.88, "medium": 1.0, "large": 1.15}
_LIN_DIMS = {"small": (1140, 720, 840), "medium": (1320, 820, 950), "large": (1480, 900, 1040)}
_WIN_DIMS = {"small": (1040, 660, 760), "medium": (1140, 720, 840), "large": (1320, 820, 950)}


def _tls_context():
    """TLS context with certificate verification (certifi if available, the system store if not)."""
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


class SondaApp(tk.Tk):
    def __init__(self):
            super().__init__(className="nexus-sonda")
            self.cfg = load_cfg()
            set_dpi_cfg(self.cfg)
            self.i18n = load_lang(self.cfg.get("LANG", "en"))
            self.tr = lambda k, fb="": self.i18n.get(k, fb).replace("\\n", "\n")
            import workers as _wk; _wk.set_translator(self.tr)
            self.dev_mode = False
            self.selected_card = None
            self.busy = False
            self.writing = False      # True only while a drive is being written (set by the flash worker)
            self.ui_scale = self.cfg.get("UI_SCALE", "medium")
            raw_v = (ROOT_DIR / "VERSION").read_text(encoding="utf-8").strip() if (ROOT_DIR / "VERSION").exists() else "0.5.0"
            self.ver, _, self.codename = [x.strip() for x in raw_v.partition("|")]
            self.title(f"Nexus Sonda v{self.ver}" + (f" — {self.codename}" if self.codename else ""))
            self._apply_window_geometry()
            self.style = ttk.Style(self)
            if "clam" in self.style.theme_names():
                self.style.theme_use("clam")
            self._build_ui()
            self.apply_theme(self.cfg.get("THEME", "dark"))
            self._scale_fonts(self)
            self.protocol("WM_DELETE_WINDOW", self._request_close)
            self.after(200, self._check_sys_deps)

    def _request_close(self):
        """Close the window. While a drive is being written it never closes. While the program is only busy (downloading,
        checking the cache...) the user is asked, so a stuck window can always be left."""
        if self.writing:
            messagebox.showinfo(self.tr("GUI_CLOSE_WRITING_T", "Nexus Sonda"), self.tr("GUI_CLOSE_WRITING", "A drive is being written right now. Wait until it finishes before closing the program."), parent=self)
            return
        if self.busy and not messagebox.askyesno(self.tr("GUI_CLOSE_BUSY_T", "Nexus Sonda"), self.tr("GUI_CLOSE_BUSY", "An operation is still in progress (nothing is being written to a drive).\n\nClose Nexus Sonda anyway?"), icon="warning", parent=self):
            return
        self.destroy()

    def _check_sys_deps(self):
        if os.name == 'nt':
            return
            import shutil
            req = {"git": "git", "sfdisk": "fdisk", "mkfs.exfat": "exfatprogs", "partprobe": "parted", "lsblk": "util-linux"}
            miss = sorted({pkg for cmd, pkg in req.items() if not shutil.which(cmd)})
            if miss:
                pk = ", ".join(miss)
                self.log(self.tr("GUI_DEPS_LOG", "[DEPS] Missing packages: {pkgs}").format(pkgs=pk))
                if messagebox.askyesno(self.tr("GUI_DEPS_T", "System dependencies"), self.tr("GUI_DEPS_Q", "Missing required packages: {pkgs}.\n\nTry to install them now with apt?").format(pkgs=pk), parent=self):
                    import shlex
                    subprocess.Popen(["x-terminal-emulator", "-e", "bash", "-c", f"sudo apt-get update && sudo apt-get install -y {' '.join(miss)}; read -p {shlex.quote(self.tr('GUI_PRESS_ENTER', 'Press Enter to close...'))}"])

    def _apply_window_geometry(self):
            dims = _WIN_DIMS if os.name == "nt" else _LIN_DIMS
            w, h_norm, _ = dims.get(self.ui_scale, dims["medium"])
            sw, sh = max(800, self.winfo_screenwidth()), max(600, self.winfo_screenheight())
            min_w, min_h = 760, 540
            if dpi_factor() != 1.0:   # Windows with DPI > 100 %: same proportions as on Linux, without going off screen
                w, h_norm = min(px(w), sw - 24), min(px(h_norm), sh - 72)
                min_w, min_h = px(min_w), px(min_h)
            self.geometry(f"{w}x{h_norm}")
            self.minsize(min(min_w, sw - 32), min(min_h, sh - 48))

    def _scale_fonts(self, root_w):
            import tkinter.font as tkfont
            mult = (_WIN_MULT if os.name == "nt" else _LIN_MULT).get(self.ui_scale, 1.0 if os.name == "nt" else 1.15)
            fmin = 8 if os.name == "nt" else 9
            mult *= ui_adjust(self.cfg)   # ajuste fino opcional (UI_ADJUST en settings.conf)
            if root_w is self and hasattr(self, "sidebar"):
                self.sidebar.configure(width=px(220 * mult))
            for ch in root_w.winfo_children():
                self._scale_child_pixels(ch)
                try:
                    if hasattr(ch, "_base_font") and hasattr(ch, "draw") and hasattr(ch, "cv"):
                        fam, sz, wt = ch._base_font
                        ch.font = (fam, max(fmin, int(round(sz * mult))), wt)
                        ch.draw()
                        continue
                    if not hasattr(ch, "_base_font"):
                        f = ch.cget("font")
                        if f:
                            fo = tkfont.Font(font=f)
                            ch._base_font = (fo.actual("family"), abs(int(fo.actual("size"))), fo.actual("weight"))
                    if hasattr(ch, "_base_font"):
                        fam, sz, wt = ch._base_font
                        ch.configure(font=(fam, max(fmin, int(round(sz * mult))), wt))
                except Exception:
                    pass
                self._scale_fonts(ch)

    def _scale_child_pixels(self, ch):
            """Compensate the DPI in numeric padx/pady (pixels) of tk widgets. Linux: does nothing."""
            if dpi_factor() == 1.0 and not hasattr(ch, "_base_px"):
                return
            if not hasattr(ch, "_base_px"):
                base = {}
                for opt in ("padx", "pady"):   # not wraplength: tab_flash adjusts it dynamically to the container width
                    try:
                        v = str(ch.cget(opt)).strip()
                        if v.replace(".", "", 1).isdigit() and float(v) > 0:
                            base[opt] = float(v)
                    except Exception:
                        pass
                ch._base_px = base
            for opt, v in ch._base_px.items():
                try:
                    ch.configure(**{opt: px(v)})
                except Exception:
                    pass

    def _refresh_active_highlights(self):
            c = THEMES.get(self.cfg.get("THEME", "dark"), THEMES["dark"])
            for k, b in getattr(self, "nav_btns", {}).items():
                act = (k == getattr(self, "active_page", "flash"))
                b.configure(bg=c["btn"] if act else c["side"], fg="#ffffff" if act else c["fg"], relief="flat", bd=0, highlightthickness=0)
            for k, b in getattr(self, "theme_btns", {}).items():
                act = (k == self.cfg.get("THEME", "dark"))
                b.configure(bg=c["btn"] if act else c["card"]) if hasattr(b,"cv") else b.configure(bg=c["btn"] if act else c["card"], fg="#ffffff" if act else c["fg"])
            for k, b in getattr(self, "lang_btns", {}).items():
                act = (k == self.cfg.get("LANG", "en"))
                b.configure(bg=c["btn"] if act else c["card"]) if hasattr(b,"cv") else b.configure(bg=c["btn"] if act else c["card"], fg="#ffffff" if act else c["fg"])
            for k, b in getattr(self, "scale_btns", {}).items():
                act = (k == self.ui_scale)
                b.configure(bg=c["btn"] if act else c["card"]) if hasattr(b,"cv") else b.configure(bg=c["btn"] if act else c["card"], fg="#ffffff" if act else c["fg"])
            if hasattr(self,"btn_port"): self.btn_port.configure(bg=c["card"])
            if hasattr(self,"lbl_port_chk"): self.lbl_port_chk.configure(fg="#22c55e")

    def _set_busy(self, flag):
            self.busy = flag
            st = "disabled" if flag else "normal"
            for b in getattr(self, "nav_btns", {}).values(): b.configure(state=st)
            self.drive_menu.configure(state=st)
            if hasattr(self, "ed_menu"): self.ed_menu.configure(state=st)
            for btn in (self.btn_dl, self.btn_fl, self.btn_upd, self.btn_refresh, getattr(self, "btn_clear_cache", None), getattr(self, "btn_open_cache", None)):
                if btn is not None: btn.set_enabled(not flag)
            if not flag:
                if hasattr(self.pages.get("flash"), "_update_drive_alert"):
                    self.pages["flash"]._update_drive_alert()
                if hasattr(self.pages.get("flash"), "_update_cache_bar"):
                    self.pages["flash"]._update_cache_bar()

    def show_page(self, key):
            if getattr(self, "busy", False): return
            self.active_page = key
            self.selected_extra = None
            try:
                if getattr(self.pages.get("flash"), "selected_card", self.selected_card) is not None:
                    self.select_card(None)
            except Exception:
                self.selected_card = None
            for fr in self.pages.values(): fr.pack_forget()
            self.pages[key].pack(fill="both", expand=True)
            self.apply_theme(self.cfg.get("THEME", "dark"))

    def set_theme(self, th):
            self.cfg["THEME"] = th; save_cfg(self.cfg); self.apply_theme(th)

    def apply_theme(self, th):
            c = THEMES.get(th, THEMES["dark"])
            self.configure(bg=c["bg"]); self.main_pane.configure(bg=c["bg"], highlightthickness=0, bd=0)
            self.tk_setPalette(background=c["bg"], foreground=c["fg"], activeBackground="#2563eb", activeForeground="#ffffff", selectBackground="#2563eb", selectForeground="#ffffff", highlightColor="#2563eb")
            self.style.configure(".", background=c["bg"], foreground=c["fg"], fieldbackground=c["card"], bordercolor=c["border"], troughcolor=c["side"], selectbackground="#2563eb", selectforeground="#ffffff")
            for wcls in ("TEntry", "TCombobox", "TMenubutton", "Treeview", "TButton"):
                self.style.configure(wcls, background=c["card"], fieldbackground=c["card"], foreground=c["fg"], insertcolor=c["fg"], selectbackground="#2563eb", selectforeground="#ffffff")
                self.style.map(wcls, background=[("active", "#2563eb"), ("selected", "#2563eb")], fieldbackground=[("readonly", c["card"]), ("focus", c["card"])], foreground=[("active", "#ffffff"), ("selected", "#ffffff"), ("readonly", c["fg"]), ("focus", c["fg"])])
            self.style.configure("Green.Horizontal.TProgressbar", background="#10b981", troughcolor=c["side"], bordercolor=c["border"], lightcolor="#10b981", darkcolor="#059669")
            def paint(w, bg):
                for ch in w.winfo_children():
                    cls = ch.winfo_class()
                    if cls == "Frame":
                        ch.configure(bg=bg, highlightthickness=0)
                        for sub in ch.winfo_children():
                            if sub.winfo_class() == "Canvas": sub.configure(bg=bg)
                        paint(ch, bg)
                    elif cls == "Label" and ch not in (getattr(self, "hash_lbl", None), getattr(self, "lbl_def_link", None)): ch.configure(bg=bg, fg=c["fg"])
                    elif ch is getattr(self, "hash_lbl", None): ch.configure(bg=bg)
                    elif cls == "Button" and ch is not getattr(self, "btn_self_upd", None): ch.configure(bg=c["card"], fg=c["fg"], relief="flat", bd=0, highlightthickness=1, highlightbackground=c["border"], activebackground=c["sel"], activeforeground=c["fg"])
            self.drive_menu.config(bg=c["card"], fg=c["fg"], activebackground=c["sel"], activeforeground=c["fg"], highlightbackground=c["border"])
            self.drive_menu["menu"].config(bg=c["card"], fg=c["fg"], activebackground=c["sel"], activeforeground=c["fg"])
            if hasattr(self, "ed_menu"):
                self.ed_menu.config(bg=c["bg"], fg=c["fg"], activebackground=c["sel"], activeforeground=c["fg"], highlightbackground=c["border"])
                self.ed_menu["menu"].config(bg=c["card"], fg=c["fg"], activebackground=c["sel"], activeforeground=c["fg"])
            if hasattr(self, "ext_drive_menu"):
                self.ext_drive_menu.config(bg=c["card"], fg=c["fg"], activebackground=c["sel"], activeforeground=c["fg"], highlightbackground=c["border"])
                self.ext_drive_menu["menu"].config(bg=c["card"], fg=c["fg"], activebackground=c["sel"], activeforeground=c["fg"])
            self.sidebar.configure(bg=c["side"]); paint(self.sidebar, c["side"])
            self.content.configure(bg=c["bg"]); paint(self.content, c["bg"])
            if hasattr(self, "confirm_box"):
                self.confirm_box.configure(bg="#450a0a", highlightthickness=3, highlightbackground="#ef4444")
                self.lbl_conf.configure(bg="#450a0a", fg="#ffffff")
                for sub in self.confirm_box.winfo_children():
                    if sub.winfo_class() == "Frame":
                        sub.configure(bg="#450a0a")
                        for w in sub.winfo_children():
                            if w.winfo_class() == "Label": w.configure(bg="#450a0a", fg="#fde047")
            self.lbl_def_link.configure(bg=c["card"], fg="#38bdf8" if th=="dark" else "#0284c7"); self.mode_box.configure(bg=c["card"], highlightbackground=c["border"])
            if hasattr(self, "ext_repo_lbl"): self.ext_repo_lbl.configure(bg=c["bg"], fg="#38bdf8" if th=="dark" else "#0284c7")
            if hasattr(self, "drv_warn_lbl"): self.drv_warn_lbl.configure(bg="#451a03" if th=="dark" else "#fef3c7", fg="#fbbf24" if th=="dark" else "#92400e")
            self._refresh_active_highlights()
            for cid, (f, t_lbl, d_lbl) in self.card_btns.items():
                sel = (cid == getattr(self.pages.get("flash"), "selected_card", self.selected_card))
                bg = ("#1e3a8a" if th == "dark" else "#dbeafe") if sel else c["card"]
                fg_t = ("#ffffff" if th == "dark" else "#0f172a") if sel else c["fg"]
                fg_d = ("#bfdbfe" if th == "dark" else "#334155") if sel else c["muted"]
                f.configure(bg=bg, relief="flat", bd=0, highlightthickness=2, highlightbackground=c["btn"] if sel else c["border"])
                for sub in f.winfo_children():
                    if sub.winfo_class() == "Frame":
                        sub.configure(bg=bg)
                        for s2 in sub.winfo_children():
                            if s2.winfo_class() == "Frame": s2.configure(bg=bg)
                t_lbl.configure(bg=bg, fg=fg_t)
                d_lbl.configure(bg=bg, fg=fg_d)
            for card, t_lbl, d_lbl in getattr(self, "extra_cards", []):
                card.configure(bg=c["card"])
                for sub in card.winfo_children():
                    sub.configure(bg=c["card"])
                    for s2 in sub.winfo_children():
                        if s2.winfo_class() in ("Frame", "Canvas"): s2.configure(bg=c["card"])
                t_lbl.configure(bg=c["card"], fg=c["fg"]); d_lbl.configure(bg=c["card"], fg=c["muted"])
            for k in getattr(self, "extra_card_map", {}):
                self.pages["extras"]._paint_extra_card(k)
            lp = getattr(self.pages.get("extras"), "lorri_panel", None)
            if lp is not None: lp.restyle(c, dark=(th == "dark"))
            if "settings" in self.pages: self.pages["settings"].refresh_styles()

    def log(self, msg):
        pass


    def _sync_desktop_icon(self):
        if os.name == 'nt':
            return
        try:
            ic_dst = Path.home() / ".local/share/icons/hicolor/256x256/apps/nexus-sonda.png"
            ic_src = icon_sizes.icon_path(ICON_FILE.parent, icon_sizes.DESKTOP_SIZE) or ICON_FILE
            if not icon_sizes.same_file(ic_src, ic_dst):      # by content: a new logo is picked up even with an older date
                ic_dst.parent.mkdir(parents=True, exist_ok=True)
                __import__("shutil").copy2(ic_src, ic_dst)
                try:   # best effort: ask the desktop to forget the old icon
                    subprocess.run(["gtk-update-icon-cache", "-f", "-t", str(ic_dst.parents[3])],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
                except Exception:
                    pass
            appimg = os.environ.get("APPIMAGE", "")
            if appimg and Path(appimg).is_file():
                dsk = Path.home() / ".local/share/applications/nexus-sonda.desktop"
                lines = ["[Desktop Entry]", "Type=Application", "Name=Nexus Sonda", f"Exec={appimg}", f"Icon={ic_dst}", "StartupWMClass=nexus-sonda", "Categories=Utility;System;", "Terminal=false", ""]
                txt = chr(10).join(lines)
                if not dsk.exists() or dsk.read_text(encoding="utf-8") != txt:
                    dsk.parent.mkdir(parents=True, exist_ok=True)
                    dsk.write_text(txt, encoding="utf-8")
        except Exception:
            pass

    def _load_icons(self):
        """Smooth pre-scaled icons when shipped; otherwise the old (jagged) subsample of the big PNG."""
        try:
            dpi = self.winfo_fpixels("1i")
        except Exception:
            dpi = 96
        d = ICON_FILE.parent
        side = icon_sizes.icon_path(d, icon_sizes.pick_size(dpi))
        wins = [icon_sizes.icon_path(d, n) for n in icon_sizes.WINDOW_SIZES]
        if side and all(wins):
            return tk.PhotoImage(file=str(side)), [tk.PhotoImage(file=str(w)) for w in wins]
        raw = tk.PhotoImage(file=str(ICON_FILE))
        return (raw.subsample(max(1, raw.width() // 56)),
                [raw.subsample(max(1, raw.width() // 128))])

    def _build_ui(self):
        self.main_pane = tk.Frame(self); self.main_pane.pack(fill="both", expand=True)
        self.sidebar = tk.Frame(self.main_pane, width=220); self.sidebar.pack(side="left", fill="y"); self.sidebar.pack_propagate(False)
        if ICON_FILE.exists():
            try:
                self._side_icon, win_icons = self._load_icons()
                self.iconphoto(True, *win_icons)
                self.after(600, self._sync_desktop_icon)
                tk.Label(self.sidebar, image=self._side_icon).pack(pady=(16, 4))
            except Exception: pass
        tk.Label(self.sidebar, text="NEXUS SONDA", font=("Sans", 12, "bold")).pack(pady=(4, 0))
        v_lbl = f"v{self.ver}" + (f" • {self.codename}" if self.codename else "")
        tk.Label(self.sidebar, text=v_lbl, font=("Sans", 8, "bold")).pack(pady=(0, 14))
        self.content = tk.Frame(self.main_pane); self.content.pack(side="left", fill="both", expand=True, padx=16, pady=14)
        self.pages, self.nav_btns, self.active_page = {}, {}, "flash"
        for key, label in [("flash", "💽  " + self.tr("GUI_TAB_FLASH", "Flashing / Image")), ("extras", "🧰  " + self.tr("GUI_TAB_EXTRAS", "Extra Resources")), ("settings", "⚙  " + self.tr("GUI_TAB_SETTINGS", "Settings"))]:
            btn = tk.Button(self.sidebar, text=label, anchor="w", padx=16, pady=10, bd=0, command=lambda k=key: self.show_page(k))
            btn.pack(fill="x", pady=2); self.nav_btns[key] = btn
        self.pages["flash"] = FlashTab(self.content, self)
        self.pages["extras"] = ExtrasTab(self.content, self)
        self.pages["settings"] = SettingsTab(self.content, self)
        for tab in self.pages.values():
            for attr, val in tab.__dict__.items():
                if not attr.startswith("_") and attr != "app" and not hasattr(self, attr):
                    setattr(self, attr, val)
        self.bind("<Control-q>", lambda e: self._request_close())
        btn_exit = tk.Button(self.sidebar, text="⏻  " + self.tr("GUI_BTN_EXIT", "Exit"), anchor="w", padx=16, pady=10, bd=0, command=self._request_close)
        btn_exit.pack(side="bottom", fill="x", pady=(2, 8))
        self.nav_btns["exit"] = btn_exit
        btn_help = tk.Button(self.sidebar, text="❓  " + self.tr("GUI_BTN_HELP", "Help & Repo"), anchor="w", padx=16, pady=10, bd=0, command=self._show_help)
        btn_help.pack(side="bottom", fill="x", pady=2)
        self.nav_btns["help"] = btn_help
        self.btn_self_upd = tk.Button(self.sidebar, text="", anchor="w", padx=14, pady=9, bd=0, bg="#15803d", fg="#ffffff", activebackground="#166534", activeforeground="#ffffff", font=("Sans", 9, "bold"), command=self._download_self_update)
        self._remote_rel = None
        if self.cfg.get("AUTO_UPDATE_CHECK", "false").lower() == "true": self.after(1200, self._check_self_update)
        self.show_page("flash")

    def _show_help(self):
        import webbrowser
        c = THEMES.get(self.cfg.get("THEME", "dark"), THEMES["dark"])
        repo_url = json.loads((ROOT_DIR / "share/urls.json").read_text(encoding="utf-8")).get("sonda", "")
        dlg = tk.Toplevel(self); dlg.title("Nexus Sonda — " + self.tr("GUI_BTN_HELP", "Help & Repo"))
        dlg.resizable(False, False); dlg.transient(self); dlg.configure(bg=c["bg"], padx=20, pady=16)
        tk.Label(dlg, text=f"🛰️  Nexus Sonda v{self.ver}", bg=c["bg"], fg=c["fg"], font=("Sans", 12, "bold")).pack(anchor="w", pady=(0, 8))
        body = self.tr("GUI_HELP_BODY", "• 1. PSBBN Nexus / 2. Definitive: Download & prepare official builds.\n• 3. Local Image (Iris): Auto-detects Pure APA, empty Hybrid, or pre-populated exFAT images.\n• Safety: Blocks OS drives automatically and writes in bounded 8 MiB blocks.\n• Extras: Clean hidden .Trash-* folders (Fix Games Unavailable) on your nexus drive.").replace("\\n", "\n")
        tk.Label(dlg, text=body, bg=c["card"], fg=c["fg"], font=("Sans", 10), justify="left", anchor="w", wraplength=480, padx=12, pady=10).pack(fill="x", pady=(0, 10))
        if repo_url:
            r_row = tk.Frame(dlg, bg=c["bg"]); r_row.pack(fill="x", pady=(0, 12))
            tk.Label(r_row, text=self.tr("GUI_REPO_PREFIX", "💡  Official repository:"), bg=c["bg"], fg=c["fg"], font=("Sans", 10)).pack(side="left", padx=(0, 6))
            lnk = tk.Label(r_row, text=repo_url.replace("https://", ""), bg=c["bg"], fg="#38bdf8" if self.cfg.get("THEME", "dark") == "dark" else "#0284c7", font=("Sans", 10, "underline"), cursor="hand2")
            lnk.pack(side="left"); lnk.bind("<Button-1>", lambda e: webbrowser.open(repo_url))
        tk.Button(dlg, text=self.tr("MSG_ART_CLOSE", "Close"), bg="#2563eb", fg="#ffffff", font=("Sans", 9, "bold"), padx=16, pady=5, bd=0, cursor="hand2", command=dlg.destroy).pack(anchor="e")
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.update_idletasks()
        dlg.geometry(f"+{self.winfo_rootx() + max(0, (self.winfo_width() - dlg.winfo_reqwidth()) // 2)}+{self.winfo_rooty() + max(0, (self.winfo_height() - dlg.winfo_reqheight()) // 2)}")
        dlg.grab_set()

    @staticmethod
    def _ver_key(v_str):
        return ver_key(v_str)

    def _check_self_update(self, manual=False):
        import json, threading
        repo_url = json.loads((ROOT_DIR / "share/urls.json").read_text(encoding="utf-8")).get("sonda", "").rstrip("/")
        if not repo_url:
            return
        def worker():
            try:
                import ssl, urllib.request
                _ctx = _tls_context()
                slug = repo_url.split("github.com/", 1)[-1].strip("/")
                rels = []
                for ep in ("releases", "tags"):
                    try:
                        req = urllib.request.Request(f"https://api.github.com/repos/{slug}/{ep}", headers={"User-Agent": "Nexus-Sonda", "Accept": "application/vnd.github+json"})
                        with urllib.request.urlopen(req, timeout=8, context=_ctx) as r_api:
                            data = json.loads(r_api.read().decode("utf-8", errors="ignore"))
                        if isinstance(data, list) and data:
                            rels = [{"tag_name": d.get("tag_name") or d.get("name"), **d} for d in data if isinstance(d, dict)]
                            break
                    except Exception:
                        pass
                best_rel = best_self_update(rels, self.ver)
                best = str(best_rel.get("tag_name", "")).strip() if best_rel else ""
                if best:
                    self._remote_tag = best
                    self._remote_rel = best_rel
                    lbl = "⬆  " + self.tr("GUI_UPD_AVAIL", "Update available: {tag}").format(tag=best)
                    self.after(0, lambda: (self.btn_self_upd.configure(text=lbl), self.btn_self_upd.pack(side="bottom", fill="x", padx=8, pady=(2, 4))))
                elif manual:
                    self.after(0, lambda: messagebox.showinfo("Nexus Sonda", self.tr("GUI_UPD_NONE", "Nexus Sonda is up to date (v{ver}).").format(ver=self.ver), parent=self))
            except Exception as e:
                self.after(0, lambda err=e: self.log(f"[UPDATE] Check skipped: {err}"))
                if manual:
                    self.after(0, lambda: messagebox.showwarning("Nexus Sonda", self.tr("GUI_UPD_ERR", "Could not reach GitHub to check updates."), parent=self))
        threading.Thread(target=worker, daemon=True).start()

    def _download_self_update(self):
        import hashlib, json, ssl, threading, urllib.request, webbrowser
        _ctx = _tls_context()
        tag = getattr(self, "_remote_tag", None)
        rel = getattr(self, "_remote_rel", None) or {}
        if not tag or self.busy:
            return
        repo_url = json.loads((ROOT_DIR / "share/urls.json").read_text(encoding="utf-8")).get("sonda", "").rstrip("/")
        html_url = rel.get("html_url") or f"{repo_url}/releases/tag/{tag}"
        appimg = os.environ.get("APPIMAGE", "")
        assets = rel.get("assets") or []
        asset_name = pick_self_update_asset(assets, tag, os.name == "nt", appimg)
        dl_url = f"{repo_url}/releases/download/{tag}/{asset_name}"
        dl_dir = Path.home() / "Downloads"
        dest_dir = dl_dir if dl_dir.is_dir() else (Path(appimg).resolve().parent if (appimg and Path(appimg).is_file()) else Path.home())
        out_path = dest_dir / asset_name
        if not messagebox.askyesno("Nexus Sonda", self.tr("GUI_UPD_DL_ASK", "Download {asset} to {dest}?").format(tag=tag, asset=asset_name, dest=dest_dir), parent=self):
            return
        self.btn_self_upd.configure(state="disabled", text=self.tr("GUI_UPD_DLING", "⏳  Downloading..."))
        def dl_worker():
            try:
                exp_sha = ""
                for s_name in ("SHA256SUMS.txt", f"{asset_name}.sha256"):
                    try:
                        with urllib.request.urlopen(urllib.request.Request(f"{repo_url}/releases/download/{tag}/{s_name}", headers={"User-Agent": "Nexus-Sonda"}), timeout=10, context=_ctx) as r_sha:
                            sha_txt = r_sha.read().decode("utf-8", errors="ignore")
                        exp_sha = next((p[0].lower() for ln in sha_txt.splitlines() if len(p := ln.strip().split()) >= 1 and (len(p) == 1 or os.path.basename(p[-1].lstrip("*")) == asset_name)), "")
                        if exp_sha:
                            break
                    except Exception:
                        pass
                if not exp_sha:
                    raise RuntimeError("Missing asset SHA-256")
                h = hashlib.sha256()
                with urllib.request.urlopen(urllib.request.Request(dl_url, headers={"User-Agent": "Nexus-Sonda"}), timeout=30, context=_ctx) as resp, open(out_path, "wb") as f:
                    for chunk in iter(lambda: resp.read(65536), b""):
                        f.write(chunk); h.update(chunk)
                got_sha = h.hexdigest().lower()
                if got_sha != exp_sha:
                    out_path.unlink(missing_ok=True)
                    self.after(0, lambda: (self.btn_self_upd.configure(state="normal", text=self.tr("GUI_UPD_SHA_ERR_BTN", "❌  SHA-256 ERROR")), messagebox.showerror("Nexus Sonda", self.tr("GUI_UPD_SHA_BAD", "SHA-256 mismatch!").format(exp=exp_sha, got=got_sha), parent=self)))
                    return
                def ask_perm():
                    self.btn_self_upd.configure(state="normal", text=self.tr("GUI_UPD_SHA_OK_BTN", "✔  SHA-256 OK"))
                    if os.name == "nt":
                        messagebox.showinfo("Nexus Sonda", self.tr("GUI_UPD_WIN_OK", "✅ SHA-256 verified:\n{sha}\n\nDownloaded to:\n{path}").format(sha=got_sha, path=out_path), parent=self)
                    elif messagebox.askyesno("Nexus Sonda", self.tr("GUI_UPD_SHA_OK", "SHA-256 verified:\n{sha}\n\nGrant chmod +x?").format(sha=got_sha, path=out_path), parent=self):
                        os.chmod(out_path, 0o755)
                        messagebox.showinfo("Nexus Sonda", self.tr("GUI_UPD_EXEC_OK", "Executable permissions granted:\n{path}").format(path=out_path), parent=self)
                self.after(0, ask_perm)
            except Exception as e:
                self.after(0, lambda err=e: (self.log(f"[UPDATE] Download failed: {err}"), self.btn_self_upd.configure(state="normal"), messagebox.showwarning("Nexus Sonda", self.tr("GUI_UPD_DL_ERR", "Opening releases page."), parent=self), webbrowser.open(html_url)))
        threading.Thread(target=dl_worker, daemon=True).start()
