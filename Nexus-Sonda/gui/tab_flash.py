#!/usr/bin/env python3
import json, os, shutil, subprocess, threading, tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox
import config
from config import *
from widgets import PillButton, RoundedCard, RoundedProgress, make_pill_btn
from flash_errors import drive_gone, gone_message_key
from worker_safety import run_safely, ask_in_main, read_json_or
from card_actions import OnceGuard, card_action
from workers import check_disk_fit as _check_fit, open_terminal, prompt_sudo_password, popen_elevated, pick_file, resolve_custom_iris_plan, extract_hybrid_archive, remove_extracted, scan_physical_drives_labels, iris_detect_target, sync_nexus_editions_bg, prep_dl_nexus_worker, prompt_keep_downloaded_image, ask_inline_confirm
class FlashTab(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._dbl_guard = OnceGuard()
        self._build_flash_page()
    def __getattr__(self, k): return getattr(self.app, k)
    @property
    def busy(self):
        # Since Python 3.13 every Tk widget has its own method called "busy": __getattr__ is only used if the
        # attribute does NOT exist, so without this "self.busy" would be that method (always true) and the cards, the
        # refresh button and the other controls would think they are busy forever.
        return bool(self.app.busy)
    def _build_flash_page(self):
            p = self
            tk.Label(p, text=self.tr("GUI_SELECT_DISTRO","Select a PSBBN distribution:"), font=("Sans", 11, "bold")).pack(anchor="w", pady=(0, 8))
            self.card_btns = {}; self.nexus_ed_var = tk.StringVar(value="Official-Sony")
            cards = [
                ("universal",  self.tr("GUI_CARD_UNIV_TITLE", "1. Flash a PSBBN Image (Universal)"), self.tr("GUI_CARD_UNIV_DESC", self.tr("GUI_CARD_CUSTOM_DESC"))),
            ] + ([] if os.name == "nt" else [
                ("definitive", "2. PSBBN Definitive", self.tr("GUI_CARD_DEF_DESC")),
            ]) + [
                ("custom",     (self.tr("GUI_CARD_CUSTOM_TITLE", "3. Custom Image (Iris Guided)").replace("3. ", "2. ", 1) if os.name == "nt" else self.tr("GUI_CARD_CUSTOM_TITLE", "3. Custom Image (Iris Guided)")), self.tr("GUI_CARD_CUSTOM_DESC")),
            ]
            for cid, title, desc in cards:
                f = tk.Frame(p, bd=1, relief="solid", padx=10, pady=8, cursor="hand2")
                f.pack(fill="x", pady=4)
                row = tk.Frame(f); row.pack(fill="x")
                left = tk.Frame(row); left.pack(side="left", fill="x", expand=True)
                t_lbl = tk.Label(left, text=title, font=("Sans", 10, "bold"), anchor="w")
                d_lbl = tk.Label(left, text=desc, font=("Sans", 9), anchor="w")
                t_lbl.pack(fill="x"); d_lbl.pack(fill="x")
                pf = ROOT_DIR / ("share/profiles/nexus.json" if cid == "universal" else f"share/profiles/{cid}.json")
                eds = (read_json_or(pf, {}) or {}).get("editions", []) if pf.exists() else []
                if not isinstance(eds, list) or not all(isinstance(e, dict) and "label" in e and "id" in e for e in eds): eds = []
                if eds:
                    self.ed_map = {e["label"]: e["id"] for e in eds}; self.nexus_ed_var.set(eds[0]["id"])
                    self.ed_lbl_var = tk.StringVar(value=eds[0]["label"])
                    self.ed_menu = tk.OptionMenu(row, self.ed_lbl_var, *[e["label"] for e in eds], command=lambda lbl, card_id=cid: (self.nexus_ed_var.set(self.ed_map[lbl]), self.select_card(card_id)))
                    self.ed_menu.config(font=("Sans", 9, "bold"), relief="flat", bd=1, highlightthickness=1, padx=8, pady=3)
                    self.ed_card = cid
                for w in (f, row, left, t_lbl, d_lbl):
                    w.bind("<Button-1>", lambda e, c=cid: self.select_card(c))
                    w.bind("<Double-Button-1>", lambda e, c=cid: self._on_card_double(c))
                    w.bind("<Enter>", lambda e, c=cid: self._hover_flash_card(c, True))
                    w.bind("<Leave>", lambda e, c=cid: self._hover_flash_card(c, False))
                self.card_btns[cid] = (f, t_lbl, d_lbl)
            self.drv_row = tk.Frame(p)
            drv_row = self.drv_row
            drv_row.pack(fill="x", pady=(12, 6))
            tk.Label(drv_row, text=self.tr("GUI_TARGET_DISK","Target drive:"), font=("Sans", 10, "bold")).pack(side="left", padx=(0, 8))
            self.drive_var = tk.StringVar(value=self.tr("GUI_SCANNING_DRIVES", "Scanning drives..."))
            self.drive_menu = tk.OptionMenu(drv_row, self.drive_var, "")
            self.drive_menu.config(font=("Sans", 10), relief="flat", bd=1, highlightthickness=1, padx=10, pady=4, anchor="w")
            self.drive_menu.pack(side="left", fill="x", expand=True, padx=(0, 8))
            self.btn_refresh = make_pill_btn(drv_row, "↻  " + self.tr("GUI_REFRESH","Refresh"), self.refresh_drives, bg="#334155", fg="#f8fafc", hover="#475569", pad_x=10, font=("Sans", 9, "bold"))
            self.btn_refresh.pack(side="left")
            self.drv_warn_lbl = tk.Label(p, text=self.tr("GUI_DRIVE_PROT_WARN", "⚠️ Protected system drive selected — connect your target drive and click Refresh."), font=("Sans", 9, "bold"), fg="#fbbf24", bg="#451a03", highlightbackground="#f59e0b", highlightthickness=1, padx=10, pady=4, anchor="w", justify="left")
            self.bar = tk.Frame(p)
            bar = self.bar
            bar.pack(fill="x", pady=(8, 6))
            self.btn_dl = make_pill_btn(bar, "⬇  " + self.tr("GUI_BTN_DL_FLASH", "Download & Flash"), self.on_download, bg="#2563eb", fg="#ffffff", hover="#1d4ed8", font=("Sans", 10, "bold"))
            self.btn_fl = make_pill_btn(bar, "💿  " + self.tr("GUI_BTN_FLASH","Flash local image (.img / .zip)"), self.on_flash_local, bg="#2563eb", fg="#ffffff", hover="#1d4ed8", font=("Sans", 10, "bold"))
            self.btn_fl.set_enabled(True)
            self.btn_fl.pack(side="left")
            if "FAST_VERIFY" not in self.cfg:
                self.cfg["FAST_VERIFY"] = "true"
                try: config.save_cfg(self.cfg)
                except Exception: pass
            self.fast_verify_var = tk.BooleanVar(value=self.cfg.get("FAST_VERIFY", "true").lower() == "true")
            self.chk_fast_verify = tk.Checkbutton(bar, text="⚡ " + self.tr("GUI_FAST_VERIFY", "Fast verification"), variable=self.fast_verify_var, command=self._on_toggle_fast_verify, font=("Sans", 9, "bold"), cursor="hand2")
            self.fast_verify_hint = tk.Label(p, text="⚡  " + self.tr("GUI_FAST_VERIFY_HINT", "Fast verification enabled (estimated check)."), font=("Sans", 9, "bold"), fg="#10b981", anchor="w", justify="left")
            self.prog_box = tk.Frame(p)
            self.prog_box.pack(fill="x")
            self.prog_var = tk.DoubleVar(value=0)
            self.prog_bar = ttk.Progressbar(self.prog_box, variable=self.prog_var, maximum=100, style="Green.Horizontal.TProgressbar")
            self.prog_bar.pack(fill="x", pady=(6, 2))
            self.status_lbl = tk.Label(self.prog_box, text=self.tr("GUI_READY","Ready."), font=("Sans", 9), anchor="w")
            self.status_lbl.pack(fill="x")
            self.hash_lbl = tk.Label(self.prog_box, text="", font=("Monospace", 8, "bold"), anchor="w")
            self.hash_lbl.pack(fill="x", pady=(1, 2))
            self.mode_box = tk.Frame(p, bd=1, relief="flat", highlightthickness=1, padx=12, pady=10)
            self.ed_row = tk.Frame(self.mode_box)
            self.upd_row = tk.Frame(self.mode_box)
            self.btn_upd = make_pill_btn(self.upd_row, "⚡  " + self.tr("GUI_BTN_UPD"), self.on_update_nondestructive, bg="#d97706", fg="#ffffff", hover="#b45309", font=("Sans", 9, "bold"))
            self.btn_upd.pack(side="left", padx=(0, 10))
            self.lbl_upd_hint = tk.Label(self.upd_row, text=self.tr("GUI_UPD_HINT"), font=("Sans", 10), anchor="w", justify="left", wraplength=660)
            self.lbl_upd_hint.pack(side="left", fill="x", expand=True)
            self.lbl_clean_hint = tk.Label(self.mode_box, text="✅  " + self.tr("GUI_CLEAN_HINT"), font=("Sans", 10), anchor="w", justify="left", wraplength=860)
            self.mode_box.bind("<Configure>", lambda e: (self.lbl_clean_hint.config(wraplength=max(320, e.width - 36)), self.lbl_upd_hint.config(wraplength=max(240, e.width - 260))))
            self.repo_row = tk.Frame(self.mode_box)
            self.lbl_repo_pre = tk.Label(self.repo_row, text=self.tr("GUI_REPO_PREFIX", "💡  Official repository:"), font=("Sans", 10), anchor="w")
            self.lbl_repo_pre.pack(side="left", padx=(0, 6))
            self.lbl_def_link = tk.Label(self.repo_row, text="", font=("Sans", 10, "underline"), fg="#38bdf8", cursor="hand2", anchor="w")
            self.lbl_def_link.pack(side="left")
            self.lbl_def_link.bind("<Button-1>", lambda e: self._open_repo())
            self.cache_bar = tk.Frame(p)
            self.cache_bar.pack(fill="x", side="bottom", pady=(8, 0))
            self.lbl_cache_stat = tk.Label(self.cache_bar, text="", font=("Sans", 8), anchor="w")
            self.lbl_cache_stat.pack(side="left")
            self.btn_clear_cache = make_pill_btn(self.cache_bar, "🗑️  " + self.tr("GUI_CACHE_CLEAR_BTN", "Clear cache"), self.on_clear_cache, bg="#334155", fg="#f8fafc", hover="#dc2626", pad_x=10, font=("Sans", 8, "bold"))
            self.btn_clear_cache.pack(side="right")
            self.btn_open_cache = make_pill_btn(self.cache_bar, "📂", self.on_open_cache, bg="#334155", fg="#f8fafc", hover="#475569", pad_x=8, font=("Sans", 8, "bold"))
            self.btn_open_cache.pack(side="right", padx=(0, 6))

            self.drive_var.trace_add("write", lambda *_: self._update_drive_alert())
            self.refresh_drives()
            self._update_cache_bar()
            self.after(3000, self._hotplug_watch)
            self.after(10, lambda: (self.select_card(None), self._on_toggle_fast_verify()))

    def _open_repo(self):
            """Open the official repository of the selected card (the Nexus card is 'universal', its key is 'nexus')."""
            import webbrowser
            key = {"universal": "nexus"}.get(self.selected_card or "definitive", self.selected_card or "definitive")
            try:
                urls = json.loads((ROOT_DIR / "share/urls.json").read_text(encoding="utf-8"))
            except Exception:
                return
            url = urls.get(key, "")
            if url.startswith("https://"):
                webbrowser.open(url)

    def _cache_stats(self):
            cdir = config.get_paths()["img"]
            if not cdir.is_dir():
                return 0, 0
            exts = (".img", ".zip", ".xz", ".7z", ".gz", ".part")
            files = [f for f in cdir.iterdir() if f.is_file() and f.name.lower().endswith(exts)]
            return len(files), sum(f.stat().st_size for f in files)

    def _update_cache_bar(self):
            if not hasattr(self, "lbl_cache_stat"):
                return
            cnt, total_b = self._cache_stats()
            sz_txt = f"{total_b / (1024**3):.2f} GB" if total_b >= 1024**3 else (f"{total_b / (1024**2):.1f} MB" if total_b > 0 else "0 B")
            lbl = self.tr("GUI_CACHE_LBL", "Downloaded image cache:")
            self.lbl_cache_stat.config(text=f"💾 {lbl} {cnt} ({sz_txt})")
            if hasattr(self, "btn_clear_cache"):
                self.btn_clear_cache.set_enabled(cnt > 0 and not getattr(self, "busy", False))

    def on_open_cache(self):
            if getattr(self, "busy", False):
                return
            cdir = config.get_paths()["img"]
            cdir.mkdir(parents=True, exist_ok=True)
            try:
                if os.name == "nt":
                    os.startfile(str(cdir))
                elif __import__("sys").platform == "darwin":
                    subprocess.Popen(["open", str(cdir)])
                else:
                    subprocess.Popen(["xdg-open", str(cdir)])
            except Exception as ex:
                messagebox.showerror("Nexus Sonda", str(ex), parent=self.app)

    def on_clear_cache(self):
            if getattr(self, "busy", False):
                return
            cnt, total_b = self._cache_stats()
            if cnt == 0:
                self._update_cache_bar()
                return
            sz_txt = f"{total_b / (1024**3):.2f} GB" if total_b >= 1024**3 else f"{total_b / (1024**2):.1f} MB"
            msg = self.tr("GUI_CACHE_CONFIRM", "Delete {cnt} cached image(s) and free {size}?").format(cnt=cnt, size=sz_txt)
            if not messagebox.askyesno("Nexus Sonda", msg, icon="warning", parent=self.app):
                return
            cdir = config.get_paths()["img"]
            exts = (".img", ".zip", ".xz", ".7z", ".gz", ".part")
            for f in list(cdir.iterdir()):
                if f.is_file() and f.name.lower().endswith(exts):
                    try:
                        f.unlink(missing_ok=True)
                    except Exception:
                        pass
            try:
                (cdir / "cache_index.json").unlink(missing_ok=True)
            except Exception:
                pass
            self._update_cache_bar()
            messagebox.showinfo("Nexus Sonda", self.tr("GUI_CACHE_CLEARED", "Image cache cleared successfully."), parent=self.app)
    def _on_toggle_fast_verify(self):
            if not hasattr(self, "fast_verify_hint"): return
            if getattr(self, "busy", False):
                self.chk_fast_verify.config(state="disabled")
                return
            self.chk_fast_verify.config(state="normal")
            c = THEMES.get(self.cfg.get("THEME", "dark"), THEMES["dark"])
            is_dark = (self.cfg.get("THEME", "dark") == "dark")
            active = bool(self.fast_verify_var.get())
            if self.cfg.get("FAST_VERIFY") != ("true" if active else "false"):
                self.cfg["FAST_VERIFY"] = "true" if active else "false"
                try: config.save_cfg(self.cfg)
                except Exception: pass
            base_txt = self.tr("GUI_FAST_VERIFY", "Fast verification")
            if active:
                self.chk_fast_verify.config(
                    text="✔  ⚡ " + base_txt,
                    fg="#ffffff", bg="#059669",
                    activeforeground="#ffffff", activebackground="#047857",
                    selectcolor="#059669", padx=8, pady=3
                )
                self.fast_verify_hint.config(
                    text="⚡  " + self.tr("GUI_FAST_VERIFY_HINT", "Fast verification enabled (estimated check)."),
                    bg=c["bg"], fg="#10b981" if is_dark else "#047857"
                )
            else:
                self.chk_fast_verify.config(
                    text="⚡ " + base_txt,
                    fg=c["fg"], bg=c["bg"],
                    activeforeground=c["fg"], activebackground=c["bg"],
                    selectcolor=c["card"], padx=6, pady=3
                )
                self.fast_verify_hint.config(
                    text="🛡️  " + self.tr("GUI_FULL_VERIFY_HINT", "Full verification (complete SHA-256 check)."),
                    bg=c["bg"], fg="#38bdf8" if is_dark else "#0284c7"
                )
            if self.chk_fast_verify.winfo_ismapped():
                self.fast_verify_hint.pack(fill="x", pady=(2, 4), after=self.bar)
            else:
                self.fast_verify_hint.pack_forget()
    def _on_card_double(self, cid):
            # Double click = press the card's button: same flow, same confirmations; nothing new, and only once.
            if getattr(self, "busy", False) or not self._dbl_guard.allow(): return
            self.select_card(cid)
            if self.selected_card != cid: return
            btn = self.btn_dl if card_action(cid) == "download" else self.btn_fl
            if btn.state["enabled"] and btn.cmd: btn.cmd()
    def _hover_flash_card(self, cid, on):
            if cid == self.selected_card or cid not in self.card_btns: return
            c = THEMES.get(self.cfg.get("THEME", "dark"), THEMES["dark"])
            f, _, _ = self.card_btns[cid]
            f.configure(highlightthickness=2, highlightbackground=c["btn"] if on else c["border"])
    def _sync_nexus_editions(self):
        if getattr(self, "_ed_synced", False): return
        self._ed_synced = True
        threading.Thread(target=sync_nexus_editions_bg, args=(self,), daemon=True).start()
    def select_card(self, cid):
            if getattr(self, "busy", False): return
            self.selected_card = cid; self.app.selected_card = cid
            self.btn_dl.pack_forget(); self.btn_fl.pack_forget(); self.chk_fast_verify.pack_forget(); self.fast_verify_hint.pack_forget()
            if cid in ("definitive", "renavi"):
                self.drv_row.pack_forget(); self.drv_warn_lbl.pack_forget(); self.prog_box.pack_forget()
            else:
                if not self.drv_row.winfo_ismapped(): self.drv_row.pack(fill="x", pady=(12, 6), before=self.bar)
                if not self.prog_box.winfo_ismapped(): self.prog_box.pack(fill="x", after=self.bar)
                self._update_drive_alert()
            if cid == "definitive":
                self.btn_dl.set_text("🚀  " + self.tr("GUI_BTN_DL","Download / Launch official")); self.btn_dl.set_enabled(True); self.btn_dl.pack(side="left")
            elif cid == "universal":
                self.btn_dl.set_text("⬇  " + self.tr("GUI_BTN_DL_FLASH", "Download & Flash")); self.btn_dl.set_enabled(True)
                self.btn_dl.pack(side="left")
                self.chk_fast_verify.pack(side="left", padx=(12, 0))
                self._on_toggle_fast_verify()
            else:
                self.btn_fl.set_enabled(True); self.btn_fl.pack(side="left")
                if cid not in ("definitive", "renavi"):
                    self.chk_fast_verify.pack(side="left", padx=(12, 0))
                self._on_toggle_fast_verify()
            self.mode_box.pack_forget(); self.upd_row.pack_forget(); self.lbl_clean_hint.pack_forget(); self.repo_row.pack_forget()
            if hasattr(self, "ed_menu"):
                if cid == getattr(self, "ed_card", ""):
                    self.ed_menu.pack(side="right", padx=(10, 0))
                    self._sync_nexus_editions()
                else:
                    self.ed_menu.pack_forget()
            if cid == "definitive":
                def_dir = config.get_paths()["img"].parent / "PSBBN-Definitive-English-Patch"
                if (def_dir / ".git").is_dir():
                    msg_def = self.tr("GUI_DEF_READY", "✅  PSBBN Definitive ready in its isolated folder (will auto-update on launch).")
                else:
                    msg_def = self.tr("GUI_DEF_ISO", "ℹ️  Downloads and runs isolated in its own folder without installing files on your system (the official installer handles its dependencies if missing).")
                self.lbl_clean_hint.config(text=msg_def)
                self.lbl_clean_hint.pack(fill="x", pady=(0, 8))
                self.lbl_repo_pre.config(text=self.tr("GUI_REPO_PREFIX", "💡  Official repository:"))
                self.lbl_def_link.config(text=self.tr("GUI_DEF_REPO_NAME", "CosmicScale / PSBBN-Definitive-Project"))
                self.repo_row.pack(fill="x", pady=(0, 2))
                self.mode_box.pack(fill="x", pady=(10, 0))
            elif cid != "definitive":
                self.upd_row.pack(fill="x", pady=(0, 12))
                self.lbl_clean_hint.config(text="✅  " + self.tr("GUI_CLEAN_HINT"))
                self.lbl_clean_hint.pack(fill="x", pady=(0, 6))
                if cid == "universal":
                    self.lbl_repo_pre.config(text=self.tr("GUI_REPO_PREFIX", "💡  Official repository:"))
                    self.lbl_def_link.config(text=self.tr("GUI_NEXUS_REPO_NAME", "Project-KOVA / psbbn-Nexus"))
                    self.repo_row.pack(fill="x", pady=(0, 2))
                self.mode_box.pack(fill="x", pady=(10, 0))
            th = self.cfg.get("THEME", "dark")
            c = THEMES.get(th, THEMES["dark"])
            for k_id, (f_c, t_l, d_l) in self.card_btns.items():
                sel_c = (k_id == self.selected_card)
                bg_c = ("#1e3a8a" if th == "dark" else "#dbeafe") if sel_c else c["card"]
                fg_t = ("#ffffff" if th == "dark" else "#0f172a") if sel_c else c["fg"]
                fg_d = ("#bfdbfe" if th == "dark" else "#334155") if sel_c else c["muted"]
                f_c.configure(bg=bg_c, highlightthickness=2, highlightbackground=c["btn"] if sel_c else c["border"])
                for sub in f_c.winfo_children():
                    if sub.winfo_class() == "Frame":
                        sub.configure(bg=bg_c)
                        for s2 in sub.winfo_children():
                            if s2.winfo_class() == "Frame": s2.configure(bg=bg_c)
                t_l.configure(bg=bg_c, fg=fg_t)
                d_l.configure(bg=bg_c, fg=fg_d)
            self.update_idletasks()
    def ask_inline(self, dev_info, desc, cb):
        ask_inline_confirm(self.app, self.tr, dev_info, desc, cb)
    def _iris_detect_target(self, target):
        return iris_detect_target(self.app, target, self.tr)
    def _confirm_and_start_update(self, sel_drv, dev, img):
            if not _check_fit(img, dev, parent=self.app):
                return
            rc_i, det_img = self._iris_detect_target(img)
            if rc_i != 0 or det_img.get("architecture") != "HYBRID_APA_EXFAT":
                messagebox.showerror(self.tr("GUI_UPD_NOUPD_T", "Update without formatting"), self.tr("GUI_UPD_IMG_BAD", "The selected image is not a valid Hybrid APA + exFAT system to update."), parent=self.app)
                return
            rc_d, det_dev = self._iris_detect_target(dev)
            if rc_d < 0:
                return
            if rc_d != 0 or det_dev.get("architecture") != "HYBRID_APA_EXFAT":
                messagebox.showerror(self.tr("GUI_UPD_NOUPD_T", "Update without formatting"), self.tr("GUI_UPD_DEV_BAD", "The target drive does not contain a compatible Hybrid APA + exFAT system (or it is Pure APA). Use a clean install."), parent=self.app)
                return
            p_img = det_img.get("profile", "unknown")
            p_dev = det_dev.get("profile", "unknown")
            if p_img in ("nexus", "definitive") and p_dev in ("nexus", "definitive") and p_img != p_dev:
                messagebox.showerror(self.tr("GUI_PROF_MISMATCH_T", "Incompatible profile"), self.tr("GUI_PROF_MISMATCH_UPD", "Cannot update: the drive is [{dev}] and the image is [{img}].").format(dev=p_dev, img=p_img), parent=self.app)
                return
            ok_iris = messagebox.askokcancel(
                self.tr("GUI_UPD_EXP_T", "Nexus Sonda — Update [EXPERIMENTAL]"),
                self.tr("GUI_UPD_EXP_LOCAL", "⚠️ [EXPERIMENTAL] Update without formatting\n\n🔭 Iris detected:\n• Target drive: {dev} (Hybrid APA + exFAT)\n• Image: {img} ({name})\n\nOnly the system will be updated; your games partition is not touched.\nClick OK if this is correct or Cancel to abort.").format(dev=p_dev, img=p_img, name=Path(img).name),
                icon="warning",
                parent=self.app,
            )
            if not ok_iris:
                return
            self.ask_inline(sel_drv, self.tr("GUI_UPD_DESC_LOCAL", "Update system ({name}) WITHOUT formatting exFAT").format(name=Path(img).name), lambda: (self._set_busy(True), self.prog_var.set(0), self.status_lbl.config(text=self.tr("GUI_VALIDATING_TARGET", "⏳ Validating image and target drive...")), threading.Thread(target=self._run_flash_worker, args=(img, dev, "--update"), daemon=True).start()))
    def on_update_nondestructive(self):
            sel = self.drive_var.get()
            if not sel or TAG_PROTECTED in sel:
                messagebox.showwarning("🔒  " + self.tr("GUI_DRV_SEL_T", "Protected or Missing Target Drive"), self.tr("GUI_DRV_SEL_M", "🔒 The selected drive is protected or unavailable. Please select a valid unprotected target drive first."), parent=self.app); return
            dev = sel.split()[0].strip()
            if self.selected_card == "universal":
                ans = messagebox.askyesnocancel(
                    self.tr("GUI_UPD_NEXUS_T", "Update PSBBN Nexus [EXPERIMENTAL]"),
                    self.tr(
                        "GUI_UPD_NEXUS_Q",
                        "Do you want to download the new PSBBN Nexus version to update?\n\n"
                        "• Yes: Download new version / use cache\n"
                        "• No: Use local image (.img / .zip)\n"
                        "• Cancel: Exit / Abort",
                    ).replace("\\n", "\n"),
                    parent=self.app,
                )
                if ans is None:
                    return
                if ans:
                    self._set_busy(True); self.status_lbl.config(text=self.tr("GUI_CHECKING_CACHE", "Checking cache and version..."))
                    threading.Thread(target=self._prep_dl_nexus, args=(sel, dev, "--update"), daemon=True).start()
                    return
            img = pick_file(self.tr("GUI_PICK_IMG_NEXUS", "PSBBN image"))
            if not img:
                return
            self._confirm_and_start_update(sel, dev, img)
    def on_download(self):
            if self.selected_card == "definitive":
                self.log("[CMD] nexus-sonda --launch-definitive")
                env_d = dict(os.environ, SONDA_DEF_DIR=str(config.get_paths()["img"].parent / "PSBBN-Definitive-English-Patch"))
                appimg = os.environ.get("APPIMAGE")
                if appimg and os.path.isfile(appimg):
                    cmd_d = [appimg, "--launch-definitive"]
                elif getattr(__import__("sys"), "frozen", False):
                    cmd_d = [__import__("sys").executable, "--launch-definitive"]
                else:
                    cmd_d = [__import__("sys").executable, str(SONDA_PY), "--launch-definitive"]
                open_terminal(cmd_d, env=env_d, log_fn=self.log, parent=self.app); return
            sel_drv = self.drive_var.get()
            if not sel_drv or TAG_PROTECTED in sel_drv:
                messagebox.showwarning("🔒  " + self.tr("GUI_DRV_SEL_T", "Protected or Missing Target Drive"), self.tr("GUI_DRV_SEL_M", "🔒 The selected drive is protected or unavailable. Please select a valid unprotected target drive first."), parent=self.app); return
            dev = sel_drv.split()[0].strip()
            if self.selected_card != "universal":
                messagebox.showinfo("Nexus Sonda", self.tr("GUI_RENAVI_SOON", "PSBBN ReNavi: Coming Soon."), parent=self.app); return
            self._set_busy(True); self.status_lbl.config(text=self.tr("GUI_CHECKING_CACHE", "Checking cache and version..."))
            threading.Thread(target=self._prep_dl_nexus, args=(sel_drv, dev, "--flash-nexus"), daemon=True).start()
    def _prep_dl_nexus(self, sel_drv, dev, mode_flag="--flash-nexus"):
        run_safely(self, prep_dl_nexus_worker, self, sel_drv, dev, mode_flag, log=self.log, on_error=self._worker_failed)
    def _worker_failed(self, msg):
            """A background thread died: release the window and say plainly whether a drive was already being written."""
            wrote = bool(getattr(self.app, "writing", False))
            self.app.writing = False
            self._set_busy(False)
            try:
                self.select_card(self.selected_card)
            except Exception:
                pass
            self.status_lbl.config(text=self.tr("GUI_WORKER_ERR_STATUS", "Error: the operation stopped."))
            key, fb = (("GUI_WORKER_ERR_WROTE", "The operation stopped unexpectedly while a drive was being written:\n{err}\n\nDo not use that drive as it is: repeat the flash or the update.")
                       if wrote else
                       ("GUI_WORKER_ERR_SAFE", "The operation stopped unexpectedly before anything was written to a drive:\n{err}\n\nYou can try again."))
            messagebox.showerror(self.tr("GUI_WORKER_ERR_T", "Nexus Sonda — Error"), self.tr(key, fb).format(err=msg), parent=self.app)
    def _hotplug_watch(self):
        try:
            if not getattr(self, "busy", False) and not getattr(self, "_scanning_drives", False) and getattr(self.app, "active_page", "flash") == "flash":
                devs = sorted(x.split()[0] for x in scan_physical_drives_labels()) if os.name == "nt" else sorted(x.name for x in Path("/sys/block").iterdir() if not x.name.startswith(("loop", "ram", "sr", "dm-")))
                if getattr(self, "_last_sys_devs", None) is None:
                    self._last_sys_devs = devs
                elif devs != self._last_sys_devs:
                    self._last_sys_devs = devs
                    self.refresh_drives()
        except Exception:
            pass
        self.after(3000, self._hotplug_watch)
    def refresh_drives(self):
        if getattr(self, "_scanning_drives", False): return
        self._scanning_drives = True
        seq = getattr(self, "_scan_seq", 0) + 1
        self._scan_seq = seq
        self.drive_var.set(self.tr("GUI_SCANNING_DRIVES", "Scanning drives..."))
        if hasattr(self, "btn_refresh"):
            self.btn_refresh.set_enabled(False)
        def _bg():
            try:
                items = scan_physical_drives_labels()
            except Exception as ex:
                items = []
                self.after(0, lambda m=str(ex): self.log(f"[DRIVES] Scan warn: {m}"))
            self.after(0, lambda: self._apply_drive_scan(seq, items))
        threading.Thread(target=_bg, daemon=True).start()
    def _apply_drive_scan(self, seq, items):
            self._scanning_drives = False
            if seq != getattr(self, "_scan_seq", 0): return
            if hasattr(self, "btn_refresh") and not getattr(self, "busy", False):
                self.btn_refresh.set_enabled(True)
            menu = self.drive_menu["menu"]; menu.delete(0, "end")
            for it in items: menu.add_command(label=it, command=lambda v=it: self.drive_var.set(v))
            self.drive_var.set(next((i for i in items if TAG_FREE in i), items[0] if items else self.tr("GUI_NO_DISKS", "No drives")))
            self._has_free_drive = any(TAG_FREE in i for i in items)
            self._update_drive_alert()
            if hasattr(self, "btn_refresh"):
                self.btn_refresh.bg = "#059669"; self.btn_refresh.hover = "#047857"
                self.btn_refresh.set_text("✔  " + self.tr("GUI_REFRESH", "Refresh"))
                self.btn_refresh.draw(self.btn_refresh.bg)
                self.after(900, self._update_drive_alert)
    def _update_drive_alert(self):
            if not hasattr(self, "drv_warn_lbl"): return
            sel = (self.drive_var.get() or "").strip()
            has_free = getattr(self, "_has_free_drive", TAG_FREE in sel)
            is_prot = (TAG_PROTECTED in sel) or (not has_free and bool(sel) and sel != self.tr("GUI_SCANNING_DRIVES", "Scanning drives..."))
            if hasattr(self, "btn_refresh"):
                if not has_free:
                    self.btn_refresh.bg = "#d97706"; self.btn_refresh.hover = "#b45309"
                    self.btn_refresh.set_text(self.tr("GUI_REFRESH_NEEDED", "↻ Refresh!"))
                else:
                    self.btn_refresh.bg = "#334155"; self.btn_refresh.hover = "#475569"
                    self.btn_refresh.set_text("↻  " + self.tr("GUI_REFRESH", "Refresh"))
                self.btn_refresh.draw(self.btn_refresh.bg)
            if is_prot and getattr(self, "selected_card", "universal") not in ("definitive", "renavi"):
                if hasattr(self, "bar") and not self.drv_warn_lbl.winfo_ismapped():
                    self.drv_warn_lbl.pack(fill="x", pady=(0, 6), before=self.bar)
            else:
                self.drv_warn_lbl.pack_forget()
    def _run_custom_with_tpl(self, img, dev, tpl_json):
            self._set_busy(True); self.prog_var.set(0); self.status_lbl.config(text=self.tr("GUI_VALIDATING_TARGET", "⏳ Validating image and target drive..."))
            threading.Thread(target=self._run_flash_worker, args=(img, dev, "--flash-custom", None, ["--tpl", tpl_json]), daemon=True).start()
    def _cleanup_insp(self):
            tmp = getattr(self, "_insp_tmp", None)
            self._insp_tmp = None
            if tmp:
                remove_extracted(tmp)
    def _inspect_hybrid_archive(self, img):
            """Hybrid image inside an archive: it is extracted to a temporary file, Iris looks at the .img again and
            returns (extracted_img, det) or None on failure. The temporary file is deleted when the flash ends or is cancelled."""
            self._set_busy(True)
            self.status_lbl.config(text=self.tr("GUI_EXTRACT_INSPECT", "📦 Hybrid image inside an archive: decompressing it to look at its folders..."))
            box = {}
            def work():
                try:
                    box["res"] = extract_hybrid_archive(img)
                except BaseException as ex:
                    box["err"] = str(ex) or type(ex).__name__
            th = threading.Thread(target=work, daemon=True); th.start()
            while th.is_alive():
                self.app.update(); th.join(0.05)
            self._set_busy(False)
            if "err" in box:
                self.status_lbl.config(text="")
                messagebox.showerror(self.tr("GUI_IMG_INVALID_T", "Invalid image"), self.tr("GUI_EXTRACT_FAIL", "Could not decompress the image to inspect it:\n{err}").replace("\\n", "\n").format(err=box["err"]), parent=self.app)
                return None
            path, tmp = box["res"]
            self._insp_tmp = tmp
            rc, det2 = self._iris_detect_target(path)
            if rc != 0 or det2.get("architecture") != "HYBRID_APA_EXFAT":
                self._cleanup_insp()
                self.status_lbl.config(text="")
                messagebox.showerror(self.tr("GUI_IMG_INVALID_T", "Invalid image"), self.tr("GUI_IMG_INVALID_M", "The selected file is not a valid PSBBN image."), parent=self.app)
                return None
            self.log(f"[IRIS] {path} (decompressed) -> profile={det2.get('profile')} part3_has_folders={det2.get('part3_has_folders')}")
            self.status_lbl.config(text="")
            return path, det2
    def on_flash_local(self):
            self._cleanup_insp()
            sel_drv = self.drive_var.get()
            if not sel_drv or TAG_PROTECTED in sel_drv:
                messagebox.showwarning("🔒  " + self.tr("GUI_DRV_SEL_T", "Protected or Missing Target Drive"), self.tr("GUI_DRV_SEL_M", "🔒 The selected drive is protected or unavailable. Please select a valid unprotected target drive first."), parent=self.app); return
            dev = sel_drv.split()[0].strip()
            img = pick_file(self.tr("GUI_PICK_IMG", "Select PSBBN image"))
            if not img or not _check_fit(img, dev, parent=self.app): return
            iris_bin = ROOT_DIR / "lib" / "iris.py"
            res_det = subprocess.run(([__import__("sys").executable, "--internal-run", "iris", "--detect", "--json", img] if getattr(__import__("sys"), "frozen", False) else [__import__("sys").executable, str(iris_bin), "--detect", "--json", img]), capture_output=True, text=True)
            try:
                det = json.loads(res_det.stdout or "{}")
            except Exception:
                det = {}
            if res_det.returncode != 0:
                messagebox.showerror(self.tr("GUI_IMG_INVALID_T", "Invalid image"), det.get("message") or (res_det.stderr or res_det.stdout or self.tr("GUI_IMG_INVALID_M", "The selected file is not a valid image or archive.")).strip(), parent=self.app)
                return
            prof = det.get("profile", "unknown")
            arch = det.get("architecture", "UNKNOWN_OR_NON_APA")
            self.log(f"[IRIS] {img} -> profile={prof} arch={arch}")
            if arch == "UNKNOWN_OR_NON_APA":
                messagebox.showerror(self.tr("GUI_IMG_INCOMPAT_T", "Incompatible image"), self.tr("GUI_IMG_INCOMPAT_M", "The selected image does not contain a valid PlayStation 2 APA header."), parent=self.app); return
            if self.selected_card in ("custom", None):
                if det.get("compressed") and arch != "PURE_APA_NATIVE":
                    got = self._inspect_hybrid_archive(img)
                    if not got:
                        return
                    img, det = got
                plan = resolve_custom_iris_plan(self.app, det, self.tr)
                if plan.get("action") == "cancel":
                    self._cleanup_insp()
                    return
                if plan.get("action") == "tpl":
                    self.ask_inline(sel_drv, f"Flashear [{plan['label']}]: {Path(img).name}", lambda: self._run_custom_with_tpl(img, dev, plan["tpl_json"]))
                    return
                if det.get("part3_has_folders"):
                    st_msg = plan.get("status") or self.tr("GUI_IRIS_MSG_DATA", "🔭 Flashing hybrid system + exFAT with existing files...")
                    self.ask_inline(sel_drv, f"Flashear [{plan['label']}]: {Path(img).name}", lambda: (self._set_busy(True), self.prog_var.set(0), self.status_lbl.config(text=st_msg), threading.Thread(target=self._run_flash_worker, args=(img, dev, "--flash"), daemon=True).start()))
                    return
                flag = plan.get("flag", "--flash")
                st_init = plan.get("status") or self.tr("GUI_VALIDATING_TARGET", "⏳ Validating image and target drive...")
                self.ask_inline(sel_drv, f"Flashear [{plan['label']}]: {Path(img).name}", lambda: (self._set_busy(True), self.prog_var.set(0), self.status_lbl.config(text=st_init), threading.Thread(target=self._run_flash_worker, args=(img, dev, flag), daemon=True).start()))
                return
            flag = "--flash"
            tag_lbl = "Pure APA Native" if arch == "PURE_APA_NATIVE" else prof
            self.ask_inline(sel_drv, self.tr("GUI_FLASH_DESC_LOCAL", "Format and flash [{tag}]: {name}").format(tag=tag_lbl, name=Path(img).name), lambda: (self._set_busy(True), self.prog_var.set(0), self.status_lbl.config(text=self.tr("GUI_VALIDATING_TARGET", "⏳ Validating image and target drive...")), threading.Thread(target=self._run_flash_worker, args=(img, dev, flag), daemon=True).start()))
    def _run_flash_worker(self, img, dev, mode_flag="--flash-nexus", done_cb=None, extra_args=None):
            cb = done_cb or self._on_flash_done
            try:
                self._run_flash_worker_inner(img, dev, mode_flag, cb, extra_args)
            except Exception as ex:
                self.after(0, lambda m=str(ex): cb(1, m))
            finally:
                self.app.writing = False
    def _run_flash_worker_inner(self, img, dev, mode_flag, cb, extra_args):
            import shutil, shlex
            self._flash_mode = mode_flag
            if hasattr(self, "chk_fast_verify"):
                self.after(0, lambda: self.chk_fast_verify.config(state="disabled"))
            v_args = (["--verify", "fast"] if (getattr(self, "fast_verify_var", None) and self.fast_verify_var.get()) else []) + (extra_args or [])
            pw = ask_in_main(self, lambda: prompt_sudo_password(self.app, self.tr("GUI_SUDO_PROMPT", "Administrator privileges (sudo) are required to write to {dev}. Enter your user password:").format(dev=dev)))
            if pw is None:
                self.after(0, lambda: cb(126, '{"status":"cancelled"}'))
                return
            self.app.writing = True      # from here until the process ends the window must not be closed
            proc = popen_elevated(([__import__('sys').executable, mode_flag, "--img", img, "--dev", dev] if getattr(__import__('sys'), 'frozen', False) else [__import__('sys').executable, str(SONDA_PY), mode_flag, "--img", img, "--dev", dev]) + v_args + ["--confirm", "--json"], pw)
            for line in iter(proc.stderr.readline, ""):
                s = line.strip()
                if s == "STEP:EXTRACT_IMG":
                    msg_x = self.tr("GUI_EXTRACT_DL", "📦 Decompressing image archive, please wait...")
                    self.after(0, lambda m=msg_x: self.status_lbl.config(text=m))
                elif s == "VERIFYING_HASH":
                    is_fast = bool(getattr(self, "fast_verify_var", None) and self.fast_verify_var.get())
                    msg_v = self.tr("GUI_VERIFYING_FAST", "⚡ Fast verification in progress (headers & ends, ~2s)...") if is_fast else self.tr("GUI_VERIFYING_DISK", "⏳ Verifying drive and calculating SHA-256 hash... Please be patient (this may take a few minutes).")
                    self.after(0, lambda m=msg_v: (self.status_lbl.config(text="100%"), self.hash_lbl.config(text=m, fg="#fbbf24")))
                elif s == "STEP:EXPAND_FORMAT":
                    msg_e = self.tr("GUI_STEP_EXPAND", "Expanding partition and formatting exFAT (32K)...")
                    self.after(0, lambda m=msg_e: self.status_lbl.config(text=m))
                elif s == "STEP:FOLDERS_APA":
                    msg_f = self.tr("GUI_STEP_FOLDERS", "Creating PSBBN folders and verifying APA checksum...")
                    self.after(0, lambda m=msg_f: self.status_lbl.config(text=m))
                elif s.startswith("VERIFY_PROGRESS:"):
                    try:
                        parts = s.split(":", 1)[1].split("|")
                        val = float(parts[0].replace("%", "").strip())
                        mb_info = f" ({parts[1].strip()})" if len(parts) > 1 else ""
                        msg_p = self.tr("GUI_VERIFYING_PCT", "🛡️ Verifying drive: {pct}%").format(pct=int(val)) + mb_info
                        self.after(0, lambda v=val, m=msg_p: (self.prog_var.set(v), self.status_lbl.config(text=m)))
                    except ValueError:
                        pass     # a malformed progress line must never stop the operation
                elif s.startswith("PROGRESS:"):
                    parts = s.split(":", 1)[1].split("|")
                    val = float(parts[0].replace("%", "").strip())
                    mb_info = f" ({parts[1].strip()})" if len(parts) > 1 else ""
                    msg_w = self.tr("GUI_VALIDATING_TARGET", "⏳ Validating image and target drive...") if int(val) <= 0 else self.tr("GUI_WRITING_DISK", "📀 Writing drive: {pct}%").format(pct=int(val)) + mb_info
                    self.after(0, lambda v=val, m=msg_w: (self.prog_var.set(v), self.status_lbl.config(text=m)))
                self.after(0, lambda m=s: self.log(m))
            out = proc.stdout.read().strip(); rc = proc.wait()
            print(f"[FLASH-DEBUG] rc={rc} out={out!r}", flush=True)
            self.after(0, lambda: cb(rc, out))
    def _prompt_keep_downloaded_image(self, dl_path: str):
        prompt_keep_downloaded_image(self, dl_path)
    def _on_flash_done(self, rc, out):
            self._cleanup_insp()
            self._set_busy(False)
            if hasattr(self, "chk_fast_verify"): self.chk_fast_verify.config(state="normal")
            self.select_card(self.selected_card); self.log(out)
            if rc == 0:
                if os.name == "nt":
                    try:
                        self.app.deiconify(); self.app.lift(); self.app.focus_force()
                    except Exception:
                        pass
                self.prog_var.set(100); self.status_lbl.config(text=self.tr("GUI_FLASH_DONE_ST", "Flashing completed successfully."))
                try:
                    res_j = json.loads(next(l for l in reversed(out.splitlines()) if l.strip().startswith("{")))
                    ih, dh = res_j.get("image_sha256", ""), res_j.get("disk_sha256", "")
                    if ih and dh:
                        if dh == "fast_verified":
                            self.hash_lbl.config(text=f"SHA-256 IMG: {ih[:16]}... | FAST VERIFY (64M+16M)  ->  OK ✔", fg="#10b981")
                        else:
                            ok_h = (ih == dh)
                            self.hash_lbl.config(text=f"SHA-256 IMG: {ih[:16]}... | DISK: {dh[:16]}...  ->  {'OK ✔' if ok_h else 'ERROR ✖'}", fg="#10b981" if ok_h else "#ef4444")
                            if not ok_h:
                                messagebox.showerror(self.tr("GUI_ERR_T", "Nexus Sonda — Error"), self.tr("GUI_VERIFY_MISMATCH", "The SHA-256 of the written disk does not match the image."), parent=self.app); return
                except Exception:
                    pass
                dev_f = (self.drive_var.get() or "").split()[0].strip()
                mnt_parts = []
                if dev_f.startswith("/dev/"):
                    try:
                        out_m = subprocess.check_output(["lsblk", "-ln", "-o", "PATH,MOUNTPOINT", dev_f], text=True, timeout=3)
                        mnt_parts = [l.split()[0] for l in out_m.splitlines()[1:] if len(l.split()) >= 2]
                    except Exception:
                        pass
                if mnt_parts:
                    if messagebox.askyesno("Nexus Sonda", self.tr("GUI_DONE_UNMOUNT_Q", "Drive flashed and verified successfully.\n\nThe system automatically mounted the data partition. Unmount it now so you can safely remove the drive?"), parent=self.app):
                        for mp in mnt_parts:
                            subprocess.run(["udisksctl", "unmount", "-b", mp], capture_output=True)
                        messagebox.showinfo("Nexus Sonda", self.tr("GUI_UNMOUNTED", "Drive unmounted. You can now remove it safely."), parent=self.app)
                else:
                    messagebox.showinfo("Nexus Sonda", self.tr("GUI_FLASH_DONE_MSG", "Drive flashed, expanded and verified successfully.\n\nYou can now safely eject the drive.").replace("\\n", "\n"), parent=self.app)
                pending_dl = getattr(self, "_pending_nexus_dl", None)
                self._pending_nexus_dl = None
                if pending_dl:
                    self._prompt_keep_downloaded_image(pending_dl)
                self._update_cache_bar()
            elif rc in (2, 126, 130):
                msg_c = self.tr("GUI_ERR_CANCELLED", "Operation cancelled by user (code {rc}).").format(rc=rc)
                self.status_lbl.config(text=msg_c); self.hash_lbl.config(text="")
                messagebox.showinfo("Nexus Sonda", msg_c, parent=self.app)
            else:
                code_map = {
                    4: self.tr("GUI_ERR_IO_WRITE", "Disk write or verification error (code {rc}). Check your USB/SATA cable and try again.").format(rc=rc),
                    5: self.tr("GUI_ERR_PART_FMT", "Failed to partition or format the exFAT drive (code {rc}).").format(rc=rc),
                    6: self.tr("GUI_ERR_OS_PROT", "Operation blocked: the selected drive contains an operating system or is in use (code {rc}).").format(rc=rc),
                    127: self.tr("GUI_ERR_AUTH", "Administrator authorization failed or is unavailable (code {rc}).").format(rc=rc),
                }
                msg_u = code_map.get(rc, out or self.tr("GUI_FLASH_FAIL", "Flash failed (code {rc}).").format(rc=rc))
                try:
                    _j = json.loads(out.splitlines()[-1])
                    raw_m = _j.get("error_code") or _j.get("message", "")
                    if "cannot_read_target_size" in raw_m:
                        msg_u = self.tr("GUI_ERR_NO_MEDIA", "No media detected in the selected drive (0 bytes). Check that the card or disk is properly connected and press Refresh.")
                    elif "target_too_small_for_part3" in raw_m:
                        import re as _re
                        _mm = _re.search(r"need_(\d+)", raw_m)
                        _need = (int(_mm.group(1)) / (1024 ** 3)) if _mm else 0.0
                        msg_u = self.tr("GUI_ERR_TOO_SMALL_P3", "Drive too small: it needs at least {need:.2f} GiB to hold the image and the exFAT partition. Nothing was written.").format(need=_need)
                    elif "target_too_small" in raw_m:
                        msg_u = self.tr("GUI_ERR_TOO_SMALL", "The selected drive is smaller than the PSBBN image. Use a larger drive.")
                    elif "geom_mismatch" in raw_m or "part3_missing" in raw_m:
                        msg_u = self.tr("GUI_ERR_GEOM", "The drive does not have a PSBBN structure compatible with a non-destructive update. Use a clean flash instead.")
                    elif drive_gone(raw_m) or drive_gone(out):
                        msg_u = self.tr(gone_message_key(getattr(self, "_flash_mode", "") == "--update"), "The drive stopped responding or was disconnected (code {rc}).").format(rc=rc)
                    elif "template_not_found" in raw_m or "template_unreadable" in raw_m:
                        msg_u = self.tr("GUI_ERR_TEMPLATE_BAD", "The exFAT template file is missing or damaged. Nothing was written to the drive.")
                    elif "profile_unreadable" in raw_m:
                        msg_u = self.tr("GUI_ERR_PROFILE_BAD", "A profile file of the program is damaged. Nothing was written to the drive. Reinstall Nexus Sonda and try again.")
                    elif "profile_mismatch" in raw_m:
                        msg_u = self.tr("GUI_ERR_PROFILE", "The selected image does not match the chosen PSBBN profile.")
                    elif raw_m:
                        msg_u = self.tr("GUI_ERR_CODE", "{msg} (code {rc})").format(msg=raw_m, rc=rc)
                except Exception:
                    pass
                self.status_lbl.config(text=msg_u); self.hash_lbl.config(text="SHA-256: ERROR ✖", fg="#ef4444"); messagebox.showerror(self.tr("GUI_ERR_T", "Nexus Sonda — Error"), msg_u, parent=self.app)
