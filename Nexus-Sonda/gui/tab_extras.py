#!/usr/bin/env python3
import os
import shutil
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
import config
from config import *
from widgets import PillButton, make_pill_btn
from card_actions import OnceGuard
import nexus_target

TRASH_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini", ".Spotlight-V100", ".Trashes", ".fseventsd", "$RECYCLE.BIN", "System Volume Information"}

def _clean_trash_tree(target_dir: Path) -> int:
    removed = 0
    for cur_root, dirs, files in os.walk(target_dir, topdown=True):
        for d in list(dirs):
            if d in TRASH_NAMES or d.startswith(".Trash"):
                shutil.rmtree(Path(cur_root) / d, ignore_errors=True)
                dirs.remove(d)
                removed += 1
        for fn in files:
            if fn in TRASH_NAMES or fn.startswith("._"):
                try:
                    (Path(cur_root) / fn).unlink()
                    removed += 1
                except Exception:
                    pass
    return removed

class ExtrasTab(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._dbl_guard = OnceGuard()
        self.lorri_panel = None
        self._build_extras_page()

    def __getattr__(self, k):
        return getattr(self.app, k)

    @property
    def busy(self):
        # See FlashTab.busy: since Python 3.13 "busy" already exists on every Tk widget (it is a method, always true).
        return bool(self.app.busy)

    def _build_extras_page(self):
        p = self
        tk.Label(p, text=self.tr("GUI_EXTRAS_HDR"), font=("Sans", 11, "bold")).pack(anchor="w", pady=(0, 8))
        self.extra_cards = []
        self.extra_card_map = {}
        self.extra_btns = []
        self.selected_extra = None

        card = tk.Frame(p, bd=0, relief="flat", padx=12, pady=10, cursor="hand2")
        card.pack(fill="x", pady=5)
        row = tk.Frame(card)
        row.pack(fill="x")
        left = tk.Frame(row)
        left.pack(side="left", fill="x", expand=True)
        t_lbl = tk.Label(left, text="🧹  " + self.tr("GUI_EXT_NOTRASH_T"), font=("Sans", 10, "bold"), anchor="w")
        d_lbl = tk.Label(left, text=self.tr("GUI_EXT_NOTRASH_D"), font=("Sans", 9), anchor="w", justify="left")
        t_lbl.pack(fill="x")
        d_lbl.pack(fill="x")

        ebtn = make_pill_btn(row, "🧹  " + self.tr("GUI_EXT_NOTRASH_B"), self.run_notrash, bg="#059669", fg="#ffffff", hover="#047857", pad_x=12, font=("Sans", 9, "bold"))
        ebtn.pack(side="right", padx=(10, 0))
        self.extra_btns.append(ebtn)
        self.extra_cards.append((card, t_lbl, d_lbl))
        self.extra_card_map["notrash"] = (card, t_lbl, d_lbl)
        self._bind_card_double((card, row, left, t_lbl, d_lbl), self.run_notrash)
        self._bind_card_hover("notrash", (card, row, left, t_lbl, d_lbl))

        card2 = tk.Frame(p, bd=0, relief="flat", padx=12, pady=10, cursor="hand2")
        card2.pack(fill="x", pady=5)
        row2 = tk.Frame(card2)
        row2.pack(fill="x")
        left2 = tk.Frame(row2)
        left2.pack(side="left", fill="x", expand=True)
        t_lbl2 = tk.Label(left2, text="🎮  " + self.tr("GUI_EXT_PSXCORE_T", "Create PSXCore volume & Memory Cards (Nexus)"), font=("Sans", 10, "bold"), anchor="w")
        d_lbl2 = tk.Label(left2, text=self.tr("GUI_EXT_PSXCORE_D", "Checks if PSXCORE.VOLUME and shared PS1 Memory Cards (card0/card1) exist on Nexus and creates them if missing."), font=("Sans", 9), anchor="w", justify="left")
        t_lbl2.pack(fill="x")
        d_lbl2.pack(fill="x")

        ebtn2 = make_pill_btn(row2, "🎮  " + self.tr("GUI_EXT_PSXCORE_B", "Create PSXCore"), self.run_psxcore_setup, bg="#2563eb", fg="#ffffff", hover="#1d4ed8", pad_x=12, font=("Sans", 9, "bold"))
        ebtn2.pack(side="right", padx=(10, 0))
        self.extra_btns.append(ebtn2)
        self.extra_cards.append((card2, t_lbl2, d_lbl2))
        self.extra_card_map["psxcore"] = (card2, t_lbl2, d_lbl2)
        self._bind_card_double((card2, row2, left2, t_lbl2, d_lbl2), self.run_psxcore_setup)
        self._bind_card_hover("psxcore", (card2, row2, left2, t_lbl2, d_lbl2))

        card3 = tk.Frame(p, bd=0, relief="flat", padx=12, pady=10, cursor="hand2")
        card3.pack(fill="x", pady=5)
        row3 = tk.Frame(card3)
        row3.pack(fill="x")
        left3 = tk.Frame(row3)
        left3.pack(side="left", fill="x", expand=True)
        t_lbl3 = tk.Label(left3, text="🔭  " + self.tr("GUI_EXT_LORRI_T", "Examine / repair a lost header (lorri) [experimental]"), font=("Sans", 10, "bold"), anchor="w")
        d_lbl3 = tk.Label(left3, text=self.tr("GUI_EXT_LORRI_D", "For a Nexus disk whose header was zeroed. First it only looks; it writes nothing unless you ask for it."), font=("Sans", 9), anchor="w", justify="left", wraplength=560)
        t_lbl3.pack(fill="x")
        d_lbl3.pack(fill="x")
        self.extra_cards.append((card3, t_lbl3, d_lbl3))
        self.extra_card_map["lorri"] = (card3, t_lbl3, d_lbl3)
        for w in (card3, row3, left3, t_lbl3, d_lbl3):
            w.bind("<Button-1>", lambda e: self.toggle_lorri())
        self._bind_card_hover("lorri", (card3, row3, left3, t_lbl3, d_lbl3))

        self.ext_status_lbl = tk.Label(p, text=self.tr("GUI_READY", "Ready."), font=("Sans", 9), anchor="w")
        self.ext_status_lbl.pack(fill="x", pady=(14, 2))


    def _bind_card_double(self, widgets, action):
        key = {self.run_notrash: "notrash", self.run_psxcore_setup: "psxcore"}.get(action)
        for w in widgets:
            if key:
                w.bind("<Button-1>", lambda e, k=key: self.select_extra(k), add="+")
            w.bind("<Double-Button-1>", lambda e, fn=action: self._on_extra_double(fn))

    def _bind_card_hover(self, key, widgets):
        # Same blue highlight as the cards of the flashing tab; only ONE card can be highlighted at a time.
        for w in widgets:
            w.bind("<Enter>", lambda e, k=key: self._set_hover(k))
            w.bind("<Leave>", lambda e: self.after(20, self._refresh_hover))
        if not getattr(self, "_hover_focus_bound", False):
            self._hover_focus_bound = True
            # A dialog (Fix Trash result, folder picker...) swallows the <Leave>: when the window gets the focus
            # back, look again at where the pointer really is.
            self.winfo_toplevel().bind("<FocusIn>", lambda e: self.after(50, self._refresh_hover), add="+")

    def _set_hover(self, key):
        for k in self.extra_card_map:
            self._paint_extra_card(k, k == key)

    def _refresh_hover(self):
        # Highlight the card under the pointer (none if it is elsewhere). Moving between a card's own widgets
        # also fires <Leave>, so this is decided by position, not by the event.
        try:
            if not self.winfo_ismapped():
                return
            w = self.winfo_containing(*self.winfo_pointerxy())
            key = None
            if w is not None:
                for k, (card, _t, _d) in self.extra_card_map.items():
                    if w == card or str(w).startswith(str(card) + "."):   # '.!frame2' is not inside '.!frame'
                        key = k
                        break
            self._set_hover(key)
        except Exception:
            pass

    def _on_extra_double(self, action):
        # Double click = press the card's button: the same function, once, and not during another operation.
        if getattr(self, "busy", False) or not self._dbl_guard.allow():
            return
        action()

    def _paint_extra_card(self, key, hover=False):
        if key not in getattr(self, "extra_card_map", {}):
            return
        th = self.cfg.get("THEME", "dark")
        c = THEMES.get(th, THEMES["dark"])
        card, t_lbl, d_lbl = self.extra_card_map[key]
        card.configure(bg=c["card"], highlightthickness=2, highlightbackground=c["btn"] if (hover or key == self.selected_extra) else c["border"])
        for sub in card.winfo_children():
            sub.configure(bg=c["card"])
            for s2 in sub.winfo_children():
                if s2.winfo_class() in ("Frame", "Canvas"):
                    s2.configure(bg=c["card"])
        t_lbl.configure(bg=c["card"], fg=c["fg"])
        d_lbl.configure(bg=c["card"], fg=c["muted"])

    def select_extra(self, key):
        """Selects a card of the tab. Only the lorri card has a panel: selecting any other card hides it."""
        if self.app.busy:
            return
        self.selected_extra = key
        if key != "lorri" and self.lorri_panel is not None and self.lorri_panel.winfo_ismapped():
            self.lorri_panel.pack_forget()
        for k in self.extra_card_map:
            self._paint_extra_card(k)

    def toggle_lorri(self):
        """Selecting the lorri card shows its panel under the cards (like the drive row of the Flash tab); selecting it again hides it."""
        if self.app.busy:
            return
        if self.lorri_panel is None:
            from lorri_panel import LorriPanel
            self.lorri_panel = LorriPanel(self, self.app)
        if self.lorri_panel.winfo_ismapped():
            self.lorri_panel.pack_forget()
            self.select_extra(None)
        else:
            self.lorri_panel.pack(fill="x", before=self.ext_status_lbl)
            self.select_extra("lorri")
            self.app.apply_theme(self.cfg.get("THEME", "dark"))      # colours the new widgets like the rest

    def run_notrash(self):
        target = self._find_nexus_mount(self.tr("GUI_TRASH_T", "Fix Trash"))
        if target is None:
            return

        self.ext_status_lbl.config(text=self.tr("GUI_TRASH_CLEANING", "🧹 Cleaning {target}...").format(target=target))
        def _bg():
            count = _clean_trash_tree(target)
            msg = self.tr("GUI_TRASH_DONE", "Cleaned {count} hidden/trash entries on {target}.").format(count=count, target=target)
            self.after(0, lambda: (self.ext_status_lbl.config(text=msg), messagebox.showinfo(self.tr("GUI_TRASH_T", "Fix Trash"), msg, parent=self.app)))
        threading.Thread(target=_bg, daemon=True).start()

    def _find_nexus_mount(self, title) -> Path | None:
        """The Nexus drive: found by itself, or picked by the user and then checked. Anything else is refused."""
        found = nexus_target.find_nexus_volume()
        if found is not None:
            return found
        chosen = filedialog.askdirectory(title=self.tr("GUI_EXT_PICK_NEXUS", "Select mounted NEXUS drive or folder"))
        if not chosen:
            return None
        ok, why = nexus_target.check_target(Path(chosen))
        if ok:
            return nexus_target.volume_root(Path(chosen))      # always the root of the drive, never a subfolder
        key, dflt = (("GUI_EXT_REFUSE_SYSTEM", "That folder is on your computer's system drive. This tool only works on a Nexus drive, so nothing was changed.")
                     if why == "system" else
                     ("GUI_EXT_REFUSE_NOTNEXUS", "That is not a Nexus drive (a volume named NEXUS with the PSBBN folders). Nothing was changed.\n\nConnect the drive you flashed with Nexus Sonda and try again."))
        messagebox.showerror(title, self.tr(key, dflt), parent=self.app)
        return None

    def run_psxcore_setup(self):
        import hashlib
        target = self._find_nexus_mount(self.tr("GUI_PSXCORE_T", "PSXCore Nexus"))
        if target is None:
            return
        cards_dir = target / "POPS" / "CARDS" / "NX_SHARED"
        vol_file = target / "POPS" / "PSXCORE.VOLUME"
        c0 = cards_dir / "card0.vmc"
        c1 = cards_dir / "card1.vmc"
        if vol_file.is_file() and c0.is_file() and c1.is_file():
            msg_ok = self.tr("GUI_EXT_PSXCORE_EXISTS", "PSXCore volume and Memory Cards (card0.vmc, card1.vmc) already exist on {path}.").format(path=target)
            self.ext_status_lbl.config(text="✔ " + msg_ok)
            messagebox.showinfo(self.tr("GUI_PSXCORE_T", "PSXCore Nexus"), msg_ok, parent=self.app)
            return
        try:
            cards_dir.mkdir(parents=True, exist_ok=True)
            created = []
            mc = bytearray(131072)
            mc[0:2] = b"MC"
            mc[127] = 0x0E
            for f_idx in range(1, 16):
                off = f_idx * 128
                mc[off] = 0xA0
                mc[off + 8 : off + 10] = b"\xff\xff"
                mc[off + 127] = 0xA0
            for b_idx in range(1, 36):
                off = 2048 + (b_idx * 128)
                mc[off : off + 4] = b"\xff\xff\xff\xff"
                mc[off + 8 : off + 10] = b"\xff\xff"
            mc_bytes = bytes(mc)
            for cf in (c0, c1):
                if not cf.is_file():
                    cf.write_bytes(mc_bytes)
                    created.append(cf.name)
            if not vol_file.is_file():
                hdr = b"NPXV\x01\x00\x00\x00" + os.urandom(16)
                vol_file.write_bytes(hdr + hashlib.sha256(hdr).digest() + bytes(8))
                created.append(vol_file.name)
            msg_done = self.tr("GUI_EXT_PSXCORE_DONE", "Created on {path}: {items}").format(path=target, items=", ".join(created))
            self.ext_status_lbl.config(text="✔ " + msg_done)
            messagebox.showinfo(self.tr("GUI_PSXCORE_T", "PSXCore Nexus"), msg_done, parent=self.app)
        except Exception as ex:
            messagebox.showerror(self.tr("GUI_PSXCORE_T", "PSXCore Nexus"), str(ex), parent=self.app)
