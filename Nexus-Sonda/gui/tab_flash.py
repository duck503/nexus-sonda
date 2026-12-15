#!/usr/bin/env python3
import json, os, shutil, subprocess, threading, tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox
import config
from config import *
from widgets import PillButton, RoundedCard, RoundedProgress
def make_pill_btn(p, t, c, bg="#2563eb", fg="#ffffff", hover="#1d4ed8", pad_x=16, pad_y=8, font=("Sans", 10, "bold")):
    return PillButton(p, t, c, bg=bg, fg=fg, hover=hover, pad_x=pad_x, font=font)
from workers import check_disk_fit as _check_fit, open_terminal, scan_drives, prompt_sudo_password, popen_elevated, pick_file, resolve_custom_iris_plan, run_raw_hybrid_preserve_worker

class FlashTab(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._build_flash_page()
    def __getattr__(self, k): return getattr(self.app, k)

    def _build_flash_page(self):
            p = self
            tk.Label(p, text=self.tr("GUI_SELECT_DISTRO","Select a PSBBN distribution:"), font=("Sans", 11, "bold")).pack(anchor="w", pady=(0, 8))
            self.card_btns = {}; self.nexus_ed_var = tk.StringVar(value="Official-Sony")
            cards = [
                ("universal",  self.tr("GUI_CARD_UNIV_TITLE", "1. Flash a PSBBN Image (Universal)"), self.tr("GUI_CARD_UNIV_DESC", self.tr("GUI_CARD_CUSTOM_DESC"))),
                ("definitive", "2. PSBBN Definitive", self.tr("GUI_CARD_DEF_DESC")),
                ("custom",     self.tr("GUI_CARD_CUSTOM_TITLE", "3. Custom Image (Iris Guided)"), self.tr("GUI_CARD_CUSTOM_DESC")),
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
                eds = json.loads(pf.read_text()).get("editions", []) if pf.exists() else []
                if eds:
                    self.ed_map = {e["label"]: e["id"] for e in eds}; self.nexus_ed_var.set(eds[0]["id"])
                    self.ed_lbl_var = tk.StringVar(value=eds[0]["label"])
                    self.ed_menu = tk.OptionMenu(row, self.ed_lbl_var, *[e["label"] for e in eds], command=lambda lbl, card_id=cid: (self.nexus_ed_var.set(self.ed_map[lbl]), self.select_card(card_id)))
                    self.ed_menu.config(font=("Sans", 9, "bold"), relief="flat", bd=1, highlightthickness=1, padx=8, pady=3)
                    self.ed_card = cid
                for w in (f, row, left, t_lbl, d_lbl):
                    w.bind("<Button-1>", lambda e, c=cid: self.select_card(c))
                    w.bind("<Enter>", lambda e, c=cid: self._hover_flash_card(c, True))
                    w.bind("<Leave>", lambda e, c=cid: self._hover_flash_card(c, False))

                self.card_btns[cid] = (f, t_lbl, d_lbl)
    
            self.drv_row = tk.Frame(p)
            drv_row = self.drv_row
            drv_row.pack(fill="x", pady=(12, 6))
            tk.Label(drv_row, text=self.tr("GUI_TARGET_DISK","Target drive:"), font=("Sans", 10, "bold")).pack(side="left", padx=(0, 8))
            self.drive_var = tk.StringVar(value="Escaneando...")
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
            self.btn_fl = make_pill_btn(bar, "💿  " + self.tr("GUI_BTN_FLASH","Flash local image"), self.on_flash_local, bg="#2563eb", fg="#ffffff", hover="#1d4ed8", font=("Sans", 10, "bold"))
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
            self.confirm_box = tk.Frame(p, bd=0, relief="flat", padx=14, pady=12, bg="#450a0a", highlightbackground="#ef4444", highlightthickness=3)
            self.lbl_conf = tk.Label(self.confirm_box, text="", fg="#ffffff", bg="#450a0a", font=("Sans", 10, "bold"), anchor="w", justify="left")
            self.lbl_conf.pack(fill="x", pady=(0, 8))
            cr = tk.Frame(self.confirm_box, bg="#450a0a"); cr.pack(fill="x")
            tk.Label(cr, text="👉 Escribe YES en mayúsculas para confirmar:", fg="#fde047", bg="#450a0a", font=("Sans", 10, "bold")).pack(side="left", padx=(0, 10))
            self.ent_yes = tk.Entry(cr, font=("Monospace", 11, "bold"), width=8, justify="center", bg="#ffffff", fg="#0f172a", insertbackground="#0f172a", relief="solid", bd=2, highlightbackground="#ef4444", highlightthickness=2); self.ent_yes.pack(side="left", padx=(0, 10))
            self.btn_yes = tk.Button(cr, text="Confirmar y Ejecutar", state="disabled", bg="#dc2626", fg="#ffffff", font=("Sans", 9, "bold"), padx=10, pady=2); self.btn_yes.pack(side="left", padx=(0, 6))
            tk.Button(cr, text="Cancelar", bg="#334155", fg="#ffffff", font=("Sans", 9), padx=8, pady=2, command=lambda: (setattr(self, "_in_confirm", False), self.confirm_box.pack_forget())).pack(side="left")
            self.ent_yes.bind("<KeyRelease>", lambda e: self.btn_yes.config(state="normal" if self.ent_yes.get().strip() == "YES" else "disabled"))
    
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
            self.lbl_def_link.bind("<Button-1>", lambda e: __import__("webbrowser").open(json.loads((ROOT_DIR / "share/urls.json").read_text()).get(self.selected_card or "definitive", "")))
            self.drive_var.trace_add("write", lambda *_: self._update_drive_alert())
            self.refresh_drives()
            self.after(3000, self._hotplug_watch)
            self.after(10, lambda: (self.select_card(None), self._on_toggle_fast_verify()))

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

    def _hover_flash_card(self, cid, on):
            if cid == self.selected_card or cid not in self.card_btns: return
            c = THEMES.get(self.cfg.get("THEME", "dark"), THEMES["dark"])
            f, _, _ = self.card_btns[cid]
            f.configure(highlightthickness=2, highlightbackground=c["btn"] if on else c["border"])

    def _sync_nexus_editions(self):
            if getattr(self, "_ed_synced", False): return
            self._ed_synced = True
            def _bg():
                try:
                    pf = ROOT_DIR / "share/profiles/nexus.json"
                    data = json.loads(pf.read_text(encoding="utf-8"))
                    repo = data.get("repo", "Project-KOVA/psbbn-Nexus")
                    res = subprocess.run([str(FETCH_BIN), "--list-assets", repo], capture_output=True, text=True, timeout=10)
                    assets = json.loads(res.stdout).get("assets", [])
                    if not assets: return
                    new_eds = []
                    for a in assets:
                        lbl = a.rsplit(".", 1)[0].replace("PSBBN-Nexus-", "").replace("PSBBN-", "")
                        lbl = lbl.rsplit("-v", 1)[0].replace("-", " ").strip() or a
                        new_eds.append({"id": a, "label": lbl})
                    data["editions"] = new_eds
                    try: (config.get_paths()["cfg"] / "nexus_editions.json").write_text(json.dumps(new_eds, indent=2) + "\n", encoding="utf-8")
                    except Exception: pass
                    def _ui():
                        self.ed_map = {e["label"]: e["id"] for e in new_eds}
                        m = self.ed_menu["menu"]; m.delete(0, "end")
                        for e in new_eds:
                            m.add_command(label=e["label"], command=lambda l=e["label"]: (self.nexus_ed_var.set(self.ed_map[l]), self.ed_lbl_var.set(l), self.select_card("universal")))
                        self.ed_lbl_var.set(new_eds[0]["label"]); self.nexus_ed_var.set(new_eds[0]["id"])
                        self.log(f"[GITHUB] Ediciones sincronizadas: {[e['label'] for e in new_eds]}")
                    self.after(0, _ui)
                except Exception as ex:
                    self.after(0, lambda m=str(ex): self.log(f"[GITHUB] Sync omitido: {m}"))
            threading.Thread(target=_bg, daemon=True).start()

    def select_card(self, cid):
            if getattr(self, "busy", False): return
            self.selected_card = cid; self.app.selected_card = cid
            if not getattr(self, "_in_confirm", False): self.confirm_box.pack_forget()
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
                if not config.IS_PORTABLE:
                    msg_def += "\n\n" + self.tr("GUI_PORT_TIP", "💡 Want to avoid re-downloading images and tools? Allow Sonda to create sonda-portable-data/ in Settings")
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
            dlg = tk.Toplevel(self.app)
            dlg.title("Nexus Sonda — Confirmación")
            dlg.resizable(False, False)
            dlg.transient(self.app)
            dlg.configure(bg="#450a0a", padx=18, pady=14, highlightbackground="#ef4444", highlightthickness=2)
            tk.Label(dlg, text=f"⚠️  DISCLAIMER: Todos los datos de las particiones afectadas en {dev_info} se perderán de forma irreversible.\n\nOperación: {desc}", fg="#ffffff", bg="#450a0a", font=("Sans", 10, "bold"), anchor="w", justify="left", wraplength=460).pack(fill="x", pady=(0, 12))
            cr = tk.Frame(dlg, bg="#450a0a"); cr.pack(fill="x")
            tk.Label(cr, text="👉 Escribe YES en mayúsculas:", fg="#fde047", bg="#450a0a", font=("Sans", 10, "bold")).pack(side="left", padx=(0, 8))
            ent = tk.Entry(cr, font=("Monospace", 11, "bold"), width=8, justify="center", bg="#ffffff", fg="#0f172a", insertbackground="#0f172a", relief="solid", bd=2)
            ent.pack(side="left", padx=(0, 10))
            def _go(event=None):
                if ent.get().strip() == "YES":
                    dlg.destroy()
                    cb()
            btn_ok = tk.Button(cr, text="Confirmar", state="disabled", bg="#dc2626", fg="#ffffff", font=("Sans", 9, "bold"), padx=10, pady=3, command=_go)
            btn_ok.pack(side="left", padx=(0, 6))
            tk.Button(cr, text="Cancelar", bg="#334155", fg="#ffffff", font=("Sans", 9), padx=8, pady=3, command=dlg.destroy).pack(side="left")
            ent.bind("<KeyRelease>", lambda e: btn_ok.config(state="normal" if ent.get().strip() == "YES" else "disabled"))
            ent.bind("<Return>", _go)
            dlg.bind("<Escape>", lambda e: dlg.destroy())
            dlg.update_idletasks()
            px = self.app.winfo_rootx() + max(0, (self.app.winfo_width() - dlg.winfo_width()) // 2)
            py = self.app.winfo_rooty() + max(0, (self.app.winfo_height() - dlg.winfo_height()) // 2)
            dlg.geometry(f"+{px}+{py}")
            dlg.grab_set()
            ent.focus_force()

    def on_update_nondestructive(self):
            sel = self.drive_var.get()
            if not sel or "[SO PROTEGIDO]" in sel:
                messagebox.showwarning("🔒  " + self.tr("GUI_DRV_SEL_T", "Protected or Missing Target Drive"), self.tr("GUI_DRV_SEL_M", "🔒 The selected drive is protected or unavailable. Please select a valid unprotected target drive first.")); return
            dev = sel.split()[0].strip()
            img = pick_file("Imagen PSBBN")
            if not img or not _check_fit(img, dev): return
            u_flag = "--update"
            self.ask_inline(sel, f"Flashear sistema ({Path(img).name}) SIN formatear exFAT", lambda: (self._set_busy(True), self.prog_var.set(0), self.status_lbl.config(text=self.tr("GUI_VALIDATING_TARGET", "⏳ Validating image and target drive...")), threading.Thread(target=self._run_flash_worker, args=(img, dev, u_flag), daemon=True).start()))

    def on_download(self):
            if self.selected_card == "definitive":
                self.log("[CMD] nexus-sonda --launch-definitive")
                env_d = dict(os.environ, SONDA_DEF_DIR=str(config.get_paths()["img"].parent / "PSBBN-Definitive-English-Patch"))
                subprocess.Popen(["x-terminal-emulator", "-e", str(SONDA_BIN), "--launch-definitive"], env=env_d); return
            sel_drv = self.drive_var.get()
            if not sel_drv or "[SO PROTEGIDO]" in sel_drv:
                messagebox.showwarning("🔒  " + self.tr("GUI_DRV_SEL_T", "Protected or Missing Target Drive"), self.tr("GUI_DRV_SEL_M", "🔒 The selected drive is protected or unavailable. Please select a valid unprotected target drive first.")); return
            dev = sel_drv.split()[0].strip()
            if self.selected_card != "universal":
                messagebox.showinfo("Nexus Sonda", "PSBBN ReNavi: Próximamente / Coming Soon."); return
            self._set_busy(True); self.status_lbl.config(text="Comprobando caché y versión...")
            threading.Thread(target=self._prep_dl_nexus, args=(sel_drv, dev), daemon=True).start()

    def _prep_dl_nexus(self, sel_drv, dev):
            import json
            repo = json.loads((ROOT_DIR / "share/profiles/nexus.json").read_text()).get("repo", "Project-KOVA/psbbn-Nexus")
            cache_dir = config.get_paths()["img"]; cache_dir.mkdir(parents=True, exist_ok=True)
            kw = self.nexus_ed_var.get() or "Official-Sony"
            try:
                tag = subprocess.run([str(FETCH_BIN), "--check-tag", repo], capture_output=True, text=True, timeout=8).stdout.strip()
            except Exception:
                tag = ""
            idx_f = cache_dir / "cache_index.json"
            try: idx_data = json.loads(idx_f.read_text(encoding="utf-8")) if idx_f.exists() else {}
            except Exception: idx_data = {}
            c_key = f"{repo}::{kw}"
            entry = idx_data.get(c_key, {})
            c_path = (cache_dir / entry["file"]) if entry.get("file") else None
            if not (c_path and c_path.is_file() and c_path.stat().st_size > 10485760):
                c_path = next((x for x in sorted(cache_dir.glob("*.img"), key=lambda f: f.stat().st_mtime, reverse=True) if x.stat().st_size > 10485760), None)
            reuse_path = None
            if c_path and c_path.is_file():
                c_tag = entry.get("tag", "")
                is_latest = bool(tag and c_tag == tag)
                v_txt = f"última versión ({tag})" if is_latest else f"imagen local en caché (online: {tag or 'desconocida'})"
                ans = [None]; ev = threading.Event()
                self.after(0, lambda: (ans.__setitem__(0, messagebox.askyesnocancel("Caché PSBBN Nexus", f"Ya tienes {v_txt}:\n{c_path.name}\n\n• Sí: Reutilizar imagen en caché\n• No: Descargar de nuevo desde GitHub\n• Cancelar: Abortar")), ev.set()))
                ev.wait()
                if ans[0] is None:
                    self.after(0, lambda: (self._set_busy(False), self.status_lbl.config(text=self.tr("GUI_READY", "Ready.")))); return
                if ans[0]:
                    reuse_path = str(c_path)
                    idx_data[c_key] = {"repo": repo, "edition": kw, "tag": c_tag or tag, "file": c_path.name}
                    try: idx_f.write_text(json.dumps(idx_data, indent=2) + "\n", encoding="utf-8")
                    except Exception: pass
            def _confirm_step():
                self._set_busy(False)
                self.status_lbl.config(text=self.tr("GUI_READY", "Ready."))
                if reuse_path:
                    if not _check_fit(reuse_path, dev): return
                    self.ask_inline(sel_drv, f"Formatear y flashear (caché): {Path(reuse_path).name}", lambda: (self._set_busy(True), self.prog_var.set(0), self.status_lbl.config(text=self.tr("GUI_VALIDATING_TARGET", "⏳ Validating image and target drive...")), threading.Thread(target=self._run_flash_worker, args=(reuse_path, dev), daemon=True).start()))
                else:
                    self.ask_inline(sel_drv, f"Descargar ({kw}) y formatear disco completo", lambda: (self._set_busy(True), self.prog_var.set(0), self.status_lbl.config(text="Descargando PSBBN Nexus..."), threading.Thread(target=self._worker_dl_nexus, args=(dev, tag), daemon=True).start()))
            self.after(0, _confirm_step)

    def _worker_dl_nexus(self, dev, tag=""):
            import json
            repo = json.loads((ROOT_DIR / "share/profiles/nexus.json").read_text()).get("repo", "Project-KOVA/psbbn-Nexus")
            cache_dir = config.get_paths()["img"]; cache_dir.mkdir(parents=True, exist_ok=True)
            kw = self.nexus_ed_var.get() or "Official-Sony"
            idx_f = cache_dir / "cache_index.json"
            try: idx_data = json.loads(idx_f.read_text(encoding="utf-8")) if idx_f.exists() else {}
            except Exception: idx_data = {}
            c_key = f"{repo}::{kw}"
            proc = subprocess.Popen([str(FETCH_BIN), repo, ".img.xz,.zip,.img", str(cache_dir), kw], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            sha_state = "NONE"; dl_err = ""
            for line in proc.stderr:
                st = line.strip()
                if st == "STEP:VERIFY_DL":
                    self.after(0, lambda: self.status_lbl.config(text=self.tr("GUI_VERIFY_DL", "⏳ Comprobando hash SHA-256 de la descarga, espere por favor...")))
                elif st == "STEP:EXTRACT_DL":
                    self.after(0, lambda: self.status_lbl.config(text=self.tr("GUI_EXTRACT_DL", "📦 Descomprimiendo imagen, espere por favor...")))
                elif st == "SHA256:OK": sha_state = "OK"
                elif st.startswith("FETCH_ERR:"): dl_err = st.split(":", 1)[1]
                elif st.startswith("PROGRESS:"):
                    v = float(st.split(":",1)[1].split("%")[0])
                    self.after(0, lambda val=v: (self.prog_var.set(val), self.status_lbl.config(text=f"Descargando imagen: {int(val)}%")))
            img = proc.stdout.read().strip(); rc_dl = proc.wait()
            if rc_dl != 0 or not img:
                if "SHA256" in dl_err:
                    m_dl = self.tr("GUI_ERR_DL_SHA", "Downloaded file failed SHA-256 integrity check and was removed.")
                elif "not found" in dl_err:
                    m_dl = self.tr("GUI_ERR_DL_404", "Requested release asset was not found on GitHub.")
                else:
                    m_dl = self.tr("GUI_ERR_DL_NET", "Download failed or was interrupted (network error or GitHub unreachable).")
                self.after(0, lambda m=m_dl: (self._set_busy(False), self.select_card(self.selected_card), self.status_lbl.config(text=m), messagebox.showerror("Nexus Sonda — Error", m))); return
            idx_data[c_key] = {"repo": repo, "edition": kw, "tag": tag, "file": Path(img).name}
            try: idx_f.write_text(json.dumps(idx_data, indent=2) + "\n", encoding="utf-8")
            except Exception: pass
            dl_msg = ("✔ Descarga SHA-256 OK — Escribiendo imagen en disco...", "#10b981") if sha_state == "OK" else ("ℹ Descarga OK (sin SHA256SUMS en origen) — Escribiendo imagen...", "#38bdf8")
            self.after(0, lambda m=dl_msg: (self.hash_lbl.config(text=m[0], fg=m[1]), self.prog_var.set(0), self.status_lbl.config(text=self.tr("GUI_VALIDATING_TARGET", "⏳ Validating image and target drive..."))))
            self._run_flash_worker(img, dev)

    def _hotplug_watch(self):
            try:
                if not getattr(self, "busy", False) and not getattr(self, "_scanning_drives", False) and getattr(self.app, "active_page", "flash") == "flash":
                    devs = sorted(x.name for x in Path("/sys/block").iterdir() if not x.name.startswith(("loop", "ram", "sr", "dm-")))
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
            self.drive_var.set(self.tr("GUI_SCANNING_DRIVES", "Escaneando..."))
            if hasattr(self, "btn_refresh"):
                self.btn_refresh.set_enabled(False)
            def _fmt_sz(b):
                for u in ("B", "K", "M", "G", "T"):
                    if b < 1024: return f"{b:.1f}{u}" if u != "B" else f"{int(b)}B"
                    b /= 1024.0
                return f"{b:.1f}P"
            def _bg():
                items = []
                try:
                    raw = subprocess.check_output(["lsblk", "-b", "-J", "-d", "-o", "PATH,SIZE,MODEL"], text=True, timeout=6)
                    for d in json.loads(raw).get("blockdevices", []):
                        path = d.get("path", "")
                        if any(x in path for x in ("/loop", "/ram", "/sr")): continue
                        sz = int(d.get("size") or 0)
                        if sz <= 0: continue
                        chk = subprocess.run([str(OSDETECT_BIN), "--json", path], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, start_new_session=True)
                        tag = "[LIBRE]" if chk.returncode == 0 else "[SO PROTEGIDO]"
                        items.append(f"{path}  ({_fmt_sz(sz)})  {(d.get('model') or 'Disk').strip()[:24]}  {tag}")
                except Exception as ex:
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
            self.drive_var.set(next((i for i in items if "[LIBRE]" in i), items[0] if items else "Sin discos"))
            self._has_free_drive = any("[LIBRE]" in i for i in items)
            self._update_drive_alert()
            if hasattr(self, "btn_refresh"):
                self.btn_refresh.bg = "#059669"; self.btn_refresh.hover = "#047857"
                self.btn_refresh.set_text("✔  " + self.tr("GUI_REFRESH", "Refresh"))
                self.btn_refresh.draw(self.btn_refresh.bg)
                self.after(900, self._update_drive_alert)

    def _update_drive_alert(self):
            if not hasattr(self, "drv_warn_lbl"): return
            sel = (self.drive_var.get() or "").strip()
            has_free = getattr(self, "_has_free_drive", "[LIBRE]" in sel)
            is_prot = ("[SO PROTEGIDO]" in sel) or (not has_free and bool(sel) and sel != "Escaneando...")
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
            def _after_flash(rc, out):
                if rc != 0:
                    self._on_flash_done(rc, out); return
                try:
                    rj = json.loads(out.splitlines()[-1])
                    if rj.get("image_sha256") and rj.get("disk_sha256") and rj["image_sha256"] != rj["disk_sha256"]:
                        self._on_flash_done(4, out); return
                except Exception:
                    pass
                exlab = ROOT_DIR / "lib" / "exfatlab.sh"
                if exlab.exists():
                    self.status_lbl.config(text="Reconstruyendo Partición 3 exFAT desde plantilla...")
                    def _reb():
                        elev = ["pkexec"] if (os.geteuid() != 0 and shutil.which("pkexec")) else []
                        r2 = subprocess.run(elev + [str(exlab), "--rebuild-exfat", dev, "--template", tpl_json, "--confirm", "--json"], capture_output=True, text=True)
                        self.after(0, lambda: self._on_flash_done(0 if r2.returncode == 0 else 5, out if r2.returncode == 0 else (r2.stdout or r2.stderr)))
                    threading.Thread(target=_reb, daemon=True).start()
                else:
                    self._on_flash_done(0, out)
            threading.Thread(target=self._run_flash_worker, args=(img, dev, "--flash-custom", _after_flash), daemon=True).start()

    def on_flash_local(self):
            sel_drv = self.drive_var.get()
            if not sel_drv or "[SO PROTEGIDO]" in sel_drv:
                messagebox.showwarning("🔒  " + self.tr("GUI_DRV_SEL_T", "Protected or Missing Target Drive"), self.tr("GUI_DRV_SEL_M", "🔒 The selected drive is protected or unavailable. Please select a valid unprotected target drive first.")); return
            dev = sel_drv.split()[0].strip()
            img = pick_file("Seleccionar imagen PSBBN")
            if not img or not _check_fit(img, dev): return
            iris_bin = ROOT_DIR / "lib" / "iris.py"
            res_det = subprocess.run(["python3", str(iris_bin), "--detect", "--json", img], capture_output=True, text=True)
            try:
                det = json.loads(res_det.stdout or "{}")
            except Exception:
                det = {}
            if res_det.returncode != 0:
                messagebox.showerror("Imagen no válida", det.get("message") or (res_det.stderr or res_det.stdout or "El archivo seleccionado no es una imagen o archivo comprimido válido.").strip())
                return
            prof = det.get("profile", "unknown")
            arch = det.get("architecture", "UNKNOWN_OR_NON_APA")
            self.log(f"[IRIS] {img} -> profile={prof} arch={arch}")
            if arch == "UNKNOWN_OR_NON_APA":
                messagebox.showerror("Imagen no compatible", "La imagen seleccionada no contiene una cabecera APA válida de PlayStation 2."); return
            if self.selected_card == "custom":
                plan = resolve_custom_iris_plan(self.app, det, self.tr)
                if plan.get("action") == "cancel":
                    return
                if plan.get("action") == "tpl":
                    self.ask_inline(sel_drv, f"Flashear [{plan['label']}]: {Path(img).name}", lambda: self._run_custom_with_tpl(img, dev, plan["tpl_json"]))
                    return
                if det.get("part3_has_data"):
                    st_msg = plan.get("status") or self.tr("GUI_IRIS_MSG_DATA", "🔭 Flashing hybrid system + exFAT with existing files...")
                    def _start_preserve():
                        pw = prompt_sudo_password(self.app, self.tr("GUI_SUDO_PROMPT", "Administrator privileges (sudo) are required to write to {dev}. Enter your user password:").format(dev=dev))
                        if pw is None:
                            return
                        self._set_busy(True); self.prog_var.set(0); self.status_lbl.config(text=st_msg)
                        fv = bool(getattr(self, "fast_verify_var", None) and self.fast_verify_var.get())
                        threading.Thread(
                            target=run_raw_hybrid_preserve_worker,
                            args=(
                                img, dev, pw, fv, prof,
                                lambda v, mb: self.after(0, lambda val=v, m=mb: (self.prog_var.set(val), self.status_lbl.config(text=st_msg if int(val) <= 0 else self.tr("GUI_WRITING_DISK", "📀 Writing drive: {pct}%").format(pct=int(val)) + m))),
                                lambda m: self.after(0, lambda msg=m: self.status_lbl.config(text=msg)),
                                lambda: self.after(0, lambda: (self.status_lbl.config(text="100%"), self.hash_lbl.config(text=self.tr("GUI_VERIFYING_FAST", "⚡ Fast verification in progress...") if fv else self.tr("GUI_VERIFYING_DISK", "⏳ Verifying drive..."), fg="#fbbf24"))),
                                lambda s: self.after(0, lambda msg=s: self.log(msg)),
                                lambda rc, out: self.after(0, lambda: self._on_flash_done(rc, out)),
                            ),
                            daemon=True,
                        ).start()
                    self.ask_inline(sel_drv, f"Volcado directo [{plan['label']}]: {Path(img).name}", _start_preserve)
                    return
                flag = plan.get("flag", "--flash")
                st_init = plan.get("status") or self.tr("GUI_VALIDATING_TARGET", "⏳ Validating image and target drive...")
                self.ask_inline(sel_drv, f"Flashear [{plan['label']}]: {Path(img).name}", lambda: (self._set_busy(True), self.prog_var.set(0), self.status_lbl.config(text=st_init), threading.Thread(target=self._run_flash_worker, args=(img, dev, flag), daemon=True).start()))
                return
            flag = "--flash"
            tag_lbl = "Pure APA Native" if arch == "PURE_APA_NATIVE" else prof
            self.ask_inline(sel_drv, f"Formatear y flashear [{tag_lbl}]: {Path(img).name}", lambda: (self._set_busy(True), self.prog_var.set(0), self.status_lbl.config(text=self.tr("GUI_VALIDATING_TARGET", "⏳ Validating image and target drive...")), threading.Thread(target=self._run_flash_worker, args=(img, dev, flag), daemon=True).start()))

    def _run_flash_worker(self, img, dev, mode_flag="--flash-nexus", done_cb=None):
            cb = done_cb or self._on_flash_done
            import shutil, shlex
            if hasattr(self, "chk_fast_verify"):
                self.after(0, lambda: self.chk_fast_verify.config(state="disabled"))
            v_args = ["--verify", "fast"] if getattr(self, "fast_verify_var", None) and self.fast_verify_var.get() else []
            pw_box = [None]; ev = threading.Event()
            self.after(80, lambda: (pw_box.__setitem__(0, prompt_sudo_password(self.app, self.tr("GUI_SUDO_PROMPT", "Administrator privileges (sudo) are required to write to {dev}. Enter your user password:").format(dev=dev))), ev.set()))
            ev.wait()
            if pw_box[0] is None:
                self.after(0, lambda: cb(126, '{"status":"cancelled"}'))
                return
            proc = popen_elevated([str(SONDA_BIN), mode_flag, "--img", img, "--dev", dev] + v_args + ["--confirm", "--json"], pw_box[0])
            for line in proc.stderr:
                s = line.strip()
                if s == "STEP:EXTRACT_IMG":
                    msg_x = self.tr("GUI_EXTRACT_DL", "📦 Descomprimiendo imagen, espere por favor...")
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

    def _on_flash_done(self, rc, out):
            self._set_busy(False)
            if hasattr(self, "chk_fast_verify"): self.chk_fast_verify.config(state="normal")
            self.select_card(self.selected_card); self.log(out)
            if rc == 0:
                self.prog_var.set(100); self.status_lbl.config(text="Flasheo completado correctamente.")
                try:
                    res_j = json.loads(out.splitlines()[-1])
                    ih, dh = res_j.get("image_sha256", ""), res_j.get("disk_sha256", "")
                    if ih and dh:
                        if dh == "fast_verified":
                            self.hash_lbl.config(text=f"SHA-256 IMG: {ih[:16]}... | FAST VERIFY (64M+16M)  ->  OK ✔", fg="#10b981")
                        else:
                            ok_h = (ih == dh)
                            self.hash_lbl.config(text=f"SHA-256 IMG: {ih[:16]}... | DISK: {dh[:16]}...  ->  {'OK ✔' if ok_h else 'ERROR ✖'}", fg="#10b981" if ok_h else "#ef4444")
                            if not ok_h:
                                messagebox.showerror("Nexus Sonda — Error", "La verificación SHA-256 del disco escrito no coincide con la imagen."); return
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
                    if messagebox.askyesno("Nexus Sonda", "Disco flasheado y verificado correctamente.\n\nEl sistema ha montado automáticamente la partición de datos. ¿Desmontarla ahora para extraer la unidad con seguridad?"):
                        for mp in mnt_parts:
                            subprocess.run(["udisksctl", "unmount", "-b", mp], capture_output=True)
                        messagebox.showinfo("Nexus Sonda", "Unidad desmontada. Ya puedes extraerla con seguridad.")
                else:
                    messagebox.showinfo("Nexus Sonda", "Disco flasheado, expandido y verificado correctamente.\n\nYa puedes extraer la unidad con seguridad.")
            elif rc in (2, 126, 130):
                msg_c = self.tr("GUI_ERR_CANCELLED", "Operation cancelled by user (code {rc}).").format(rc=rc)
                self.status_lbl.config(text=msg_c); self.hash_lbl.config(text="")
                messagebox.showinfo("Nexus Sonda", msg_c)
            else:
                code_map = {
                    4: self.tr("GUI_ERR_IO_WRITE", "Disk write or verification error (code {rc}). Check your USB/SATA cable and try again.").format(rc=rc),
                    5: self.tr("GUI_ERR_PART_FMT", "Failed to partition or format the exFAT drive (code {rc}).").format(rc=rc),
                    6: self.tr("GUI_ERR_OS_PROT", "Operation blocked: the selected drive contains an operating system or is in use (code {rc}).").format(rc=rc),
                    127: self.tr("GUI_ERR_AUTH", "Administrator authorization failed or is unavailable (code {rc}).").format(rc=rc),
                }
                msg_u = code_map.get(rc, out or f"Fallo en el flasheo (código {rc}).")
                try:
                    raw_m = json.loads(out.splitlines()[-1]).get("message", "")
                    if "cannot_read_target_size" in raw_m:
                        msg_u = "No se detectó ningún medio en la unidad seleccionada (0 bytes). Comprueba que la tarjeta o disco esté bien conectado y pulsa Refresh."
                    elif "target_too_small" in raw_m:
                        msg_u = "El disco seleccionado es más pequeño que la imagen PSBBN. Usa una unidad de mayor capacidad."
                    elif "geom_mismatch" in raw_m or "part3_missing" in raw_m:
                        msg_u = "El disco no tiene una estructura PSBBN compatible para actualizar sin formatear. Usa Flash limpio en su lugar."
                    elif "profile_mismatch" in raw_m:
                        msg_u = "La imagen seleccionada no coincide con el perfil PSBBN elegido."
                    elif raw_m and rc not in code_map:
                        msg_u = f"{raw_m} (código {rc})"
                except Exception:
                    pass
                self.status_lbl.config(text=msg_u); self.hash_lbl.config(text="SHA-256: ERROR ✖", fg="#ef4444"); messagebox.showerror("Nexus Sonda — Error", msg_u)
