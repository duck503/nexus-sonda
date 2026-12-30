#!/usr/bin/env python3
"""lorri panel of the Extras tab, laid out like the Flash tab: drive menu, progress bar, status line, button.
Pop-ups are only for what the user must answer (type the drive name) or must be told (the result of a repair).
All decisions come from `lorri` through lorri_runner; this file only draws and asks."""
import threading
import tkinter as tk
from tkinter import ttk, messagebox

import lorri_runner as LR
from config import THEMES, TAG_PROTECTED, TAG_FREE
from widgets import make_pill_btn
from workers import scan_physical_drives_labels, prompt_sudo_password, pick_file


class LorriPanel(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.tr = app.tr
        self.rep = None            # last examination (a repair is offered only for that drive)
        self.rep_dev = ""
        self._running = False
        self._phase = 0
        self._tick = None
        self._scan_seq = 0
        self._build()

    # ---- drawing (same order as the Flash tab: drive, progress, status, button)
    def _build(self):
        self.drv_row = tk.Frame(self)
        self.drv_row.pack(fill="x", pady=(12, 6))
        tk.Label(self.drv_row, text=self.tr("GUI_TARGET_DISK", "Target drive:"), font=("Sans", 10, "bold")).pack(side="left", padx=(0, 8))
        self.drive_var = tk.StringVar(value=self.tr("GUI_SCANNING_DRIVES", "Scanning drives..."))
        self.drive_menu = tk.OptionMenu(self.drv_row, self.drive_var, "")
        self.drive_menu.config(font=("Sans", 10), relief="flat", bd=1, highlightthickness=1, padx=10, pady=4, anchor="w")
        self.drive_menu.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.btn_refresh = make_pill_btn(self.drv_row, "↻  " + self.tr("GUI_REFRESH", "Refresh"), self.refresh_drives, bg="#334155",
                                         fg="#f8fafc", hover="#475569", pad_x=10, font=("Sans", 9, "bold"))
        self.btn_refresh.pack(side="left")
        self.drive_var.trace_add("write", lambda *_: self._drive_changed())
        self.warn_lbl = tk.Label(self, text="", font=("Sans", 9, "bold"), anchor="w", justify="left", padx=8, pady=4)

        self.prog_var = tk.DoubleVar(value=0)
        self.prog_bar = ttk.Progressbar(self, variable=self.prog_var, maximum=100, mode="determinate", style="Green.Horizontal.TProgressbar")
        self.prog_bar.pack(fill="x", pady=(8, 2))
        self.status_lbl = tk.Label(self, text=self.tr("GUI_LORRI_INTRO"), font=("Sans", 9), anchor="w", justify="left", wraplength=620)
        self.status_lbl.pack(fill="x")
        self.bind("<Configure>", lambda e: self.status_lbl.config(wraplength=max(300, e.width - 24)))

        self.bar = tk.Frame(self)
        self.bar.pack(fill="x", pady=(8, 6))
        self.btn_examine = make_pill_btn(self.bar, "🔭  " + self.tr("GUI_LORRI_EXAMINE"), self.on_examine, bg="#7c3aed", fg="#ffffff",
                                         hover="#6d28d9", font=("Sans", 10, "bold"))
        self.btn_examine.pack(side="left")
        self.btn_repair = make_pill_btn(self.bar, "🛟  " + self.tr("GUI_LORRI_REPAIR"), self.on_repair, bg="#b45309", fg="#ffffff",
                                        hover="#92400e", font=("Sans", 10, "bold"))     # shown only when lorri says it can be repaired
        self.refresh_drives()

    def restyle(self, c, dark=True):
        """Colours the widgets that the global pass does not reach (menu button, warning). Called by the app's theme pass."""
        self.drive_menu.config(bg=c["card"], fg=c["fg"], activebackground=c["sel"], activeforeground=c["fg"], highlightbackground=c["border"])
        self.drive_menu["menu"].config(bg=c["card"], fg=c["fg"], activebackground=c["sel"], activeforeground=c["fg"])
        self.warn_lbl.config(bg="#451a03" if dark else "#fef3c7", fg="#fbbf24" if dark else "#92400e")

    # ---- drives
    def refresh_drives(self):
        if self._running:
            return
        self._scan_seq += 1
        seq = self._scan_seq
        self.drive_var.set(self.tr("GUI_SCANNING_DRIVES", "Scanning drives..."))

        def work():
            try:
                items = scan_physical_drives_labels()
            except Exception:
                items = []
            self.after(0, lambda: self._apply_scan(seq, items))
        threading.Thread(target=work, daemon=True).start()

    def _apply_scan(self, seq, items):
        if seq != self._scan_seq:
            return
        menu = self.drive_menu["menu"]
        menu.delete(0, "end")
        for it in items:
            menu.add_command(label=it, command=lambda v=it: self.drive_var.set(v))
        self.drive_var.set(next((i for i in items if TAG_FREE in i), items[0] if items else self.tr("GUI_NO_DISKS", "No drives")))

    def _drive_changed(self):
        # a different drive means a different examination: the old one no longer counts
        self.rep, self.rep_dev = None, ""
        self.btn_repair.pack_forget()
        label = self.drive_var.get()
        if LR.is_protected(label, TAG_PROTECTED):
            self.warn_lbl.config(text="⚠️ " + self.tr("GUI_LORRI_PROTECTED"))
            self.warn_lbl.pack(fill="x", pady=(0, 6), before=self.prog_bar)
        else:
            self.warn_lbl.pack_forget()
        if not self._running:
            self.status_lbl.config(text=self.tr("GUI_LORRI_INTRO"))

    def _device(self):
        dev = LR.device_of(self.drive_var.get())
        return dev if (dev.startswith("/dev/") or dev.startswith("\\\\.\\")) else ""

    # ---- running lorri (always the CLI; the GUI decides nothing about the drive)
    def _start(self):
        self._running = True
        self._phase = 0
        self.app._set_busy(True)
        self.btn_examine.set_enabled(False); self.btn_repair.set_enabled(False); self.btn_refresh.set_enabled(False)
        self.drive_menu.configure(state="disabled")
        self.prog_bar.configure(mode="indeterminate"); self.prog_bar.start(14)
        self._animate()

    def _animate(self):
        # indicative texts, in the order lorri really works (it is one process: the step shown is not a measurement)
        if not self._running:
            return
        key = LR.PHASE_KEYS[min(self._phase, len(LR.PHASE_KEYS) - 1)]
        self.status_lbl.config(text="🔭 " + self.tr(key))
        self._phase += 1
        self._tick = self.after(1600, self._animate)

    def _stop(self):
        self._running = False
        if self._tick:
            self.after_cancel(self._tick)
            self._tick = None
        self.prog_bar.stop(); self.prog_bar.configure(mode="determinate"); self.prog_var.set(0)
        self.app._set_busy(False)
        self.app.writing = False
        self.btn_examine.set_enabled(True); self.btn_repair.set_enabled(True); self.btn_refresh.set_enabled(True)
        self.drive_menu.configure(state="normal")

    def _run(self, dev, on_done, reference="", confirm="", writing=False):
        pw = prompt_sudo_password(self.app, self.tr("GUI_LORRI_SUDO").format(dev=dev))
        if pw is None:
            return
        self._start()
        self.app.writing = writing           # the window cannot be closed while lorri is writing
        cmd = LR.build_cmd(dev, reference=reference, confirm_name=confirm)

        def work():
            _rc, rep = LR.run(cmd, pw or None)
            self.after(0, lambda: (self._stop(), on_done(rep)))
        threading.Thread(target=work, daemon=True).start()

    # ---- step 1: examine (read only)
    def on_examine(self):
        dev = self._device()
        if self._running:
            return
        if not dev:
            self.status_lbl.config(text=self.tr("GUI_LORRI_NODRIVE")); return
        if LR.is_protected(self.drive_var.get(), TAG_PROTECTED):
            self.status_lbl.config(text=self.tr("GUI_LORRI_PROTECTED")); return
        self.btn_repair.pack_forget()
        self._run(dev, lambda rep: self._examined(dev, rep))

    def _examined(self, dev, rep):
        text, _key = LR.describe(rep, self.tr)
        self.status_lbl.config(text=text)
        self.rep, self.rep_dev = rep, dev
        if rep.get("state") in LR.REPAIR_STATES:
            self.btn_repair.pack(side="left", padx=(10, 0))

    # ---- step 2: repair (only after a repairable examination; the user chooses the image and types the drive name)
    def on_repair(self):
        dev = self.rep_dev
        if self._running or not (self.rep and self.rep.get("state") in LR.REPAIR_STATES and dev and dev == self._device()):
            return
        ref = pick_file(title=self.tr("GUI_LORRI_REF"))
        if not ref:
            return
        # first a read-only run WITH the reference: lorri checks that it fits this drive before anything is asked
        self._run(dev, lambda rep: self._reference_checked(dev, ref, rep), reference=ref)

    def _reference_checked(self, dev, ref, rep):
        text, _key = LR.describe(rep, self.tr)
        self.status_lbl.config(text=text)
        if rep.get("state") != "needs_confirmation":
            messagebox.showwarning(self.tr("GUI_LORRI_TITLE"), text, parent=self.app)
            return
        typed = self._ask_name(dev)
        if not LR.confirm_matches(typed, dev):
            self.status_lbl.config(text=self.tr("GUI_LORRI_CANCELLED"))
            return
        self._run(dev, lambda rep2: self._repaired(rep2), reference=ref, confirm=typed.strip(), writing=True)

    def _repaired(self, rep):
        text, key = LR.describe(rep, self.tr)
        self.status_lbl.config(text=text)
        self.rep, self.rep_dev = None, ""
        self.btn_repair.pack_forget()
        (messagebox.showinfo if rep.get("state") == "repaired" else messagebox.showwarning)(
            self.tr("GUI_LORRI_TITLE"), text, parent=self.app)

    def _ask_name(self, dev):
        """Pop-up that asks the user to type the drive name again. Returns what was typed ('' if cancelled)."""
        th = THEMES.get(self.app.cfg.get("THEME", "dark"), THEMES["dark"])
        dlg = tk.Toplevel(self.app)
        dlg.title(self.tr("GUI_LORRI_ASK_T"))
        dlg.transient(self.app); dlg.resizable(False, False)
        dlg.configure(bg=th["bg"], padx=24, pady=18)
        out = [""]
        tk.Label(dlg, text="⚠️  " + self.tr("GUI_LORRI_ASK").format(dev=dev), bg=th["bg"], fg=th["fg"], font=("Sans", 10),
                 wraplength=460, justify="left").pack(anchor="w", pady=(0, 10))
        ent = tk.Entry(dlg, font=("Sans", 12), width=36, bg=th["card"], fg=th["fg"], insertbackground=th["fg"], relief="solid", bd=1)
        ent.pack(fill="x", ipady=3, pady=(0, 14))

        def ok(_e=None):
            out[0] = ent.get(); dlg.destroy()
        bf = tk.Frame(dlg, bg=th["bg"]); bf.pack(fill="x")
        tk.Button(bf, text=self.tr("GUI_LORRI_REPAIR"), bg="#b45309", fg="#ffffff", font=("Sans", 10, "bold"), padx=16, pady=5,
                  cursor="hand2", command=ok).pack(side="right")
        tk.Button(bf, text=self.tr("GUI_CANCEL", "Cancel"), bg="#334155", fg="#ffffff", font=("Sans", 10), padx=14, pady=5,
                  cursor="hand2", command=dlg.destroy).pack(side="right", padx=(0, 10))
        ent.bind("<Return>", ok); dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.update_idletasks()
        w, h = dlg.winfo_reqwidth(), dlg.winfo_reqheight()
        dlg.geometry(f"{w}x{h}+{self.app.winfo_rootx() + max(0, (self.app.winfo_width() - w) // 2)}+{self.app.winfo_rooty() + max(0, (self.app.winfo_height() - h) // 2)}")
        dlg.grab_set(); ent.focus_force()
        self.app.wait_window(dlg)
        return out[0]
