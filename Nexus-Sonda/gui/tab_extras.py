from workers import pick_file
#!/usr/bin/env python3
import json, os, shlex, shutil, subprocess, threading, tkinter as tk, webbrowser, zipfile
from pathlib import Path
from tkinter import ttk, filedialog, messagebox, simpledialog
import config
from config import *
from widgets import PillButton, RoundedCard, RoundedProgress
def make_pill_btn(p, t, c, bg="#2563eb", fg="#ffffff", hover="#1d4ed8", pad_x=16, pad_y=8, font=("Sans", 10, "bold")):
    return PillButton(p, t, c, bg=bg, fg=fg, hover=hover, pad_x=pad_x, font=font)
from workers import check_disk_fit as _check_fit, open_terminal, scan_drives, prompt_sudo_password, popen_elevated

class ExtrasTab(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._build_extras_page()
    def __getattr__(self, k): return getattr(self.app, k)

    def _build_extras_page(self):
            p = self
            tk.Label(p, text=self.tr("GUI_EXTRAS_HDR"), font=("Sans", 11, "bold")).pack(anchor="w", pady=(0, 8))
            self.extra_cards = []
            self.ext_desc_lbls = {}
            items = [x for x in [
                ("orbluna", "🍷  " + self.tr("GUI_EXT_ORBLUNA_T"), self.tr("GUI_EXT_ORBLUNA_D"), "🍷  " + self.tr("GUI_EXT_ORBLUNA_B"), self.run_orbit_luna, "#7c3aed", "#6d28d9"),
                ("orblin",  "🐧  " + self.tr("GUI_EXT_ORBLIN_T"),  self.tr("GUI_EXT_ORBLIN_D"),  "🚀  " + self.tr("GUI_EXT_ORBLIN_B"),  self.run_orbit_linux, "#0891b2", "#0e7490"),
                ("art",     "🎨  " + self.tr("GUI_EXT_ART_T", "Check & Convert Missing PSBBN Artwork"), self.tr("GUI_EXT_ART_D", "Downloads/converts missing 256x256 covers (ART/PSBBN) & 300x125 logos (ART/SCROLL)."), "🎨  " + self.tr("GUI_EXT_ART_B", "Check Artwork"), self.run_art, "#db2777", "#be185d"),
                ("notrash", "🧹  " + self.tr("GUI_EXT_NOTRASH_T"), self.tr("GUI_EXT_NOTRASH_D"), "🧹  " + self.tr("GUI_EXT_NOTRASH_B"), self.run_notrash, "#059669", "#047857"),
                ("diag",    "🔭  " + self.tr("GUI_EXT_DIAG_T", "Iris Diagnostics & Recovery [VERY EXPERIMENTAL]"), self.tr("GUI_EXT_DIAG_D", "Read-only drive/image inspection (MBR, APA, exFAT) & experimental APA boot repair with Sector 0 backup."), "🔭  " + self.tr("GUI_EXT_DIAG_B", "Inspect / Repair"), self.run_iris_diag, "#d97706", "#b45309"),
            ] if x[0] not in ("orbluna", "diag")]
            self.selected_extra = None; self.extra_card_map = {}; self.extra_btns = []
            for key, title, desc, btn_txt, cb, bgc, hvc in items:
                card = tk.Frame(p, bd=0, relief="flat", padx=12, pady=10, cursor="hand2"); card.pack(fill="x", pady=5)
                row = tk.Frame(card); row.pack(fill="x")
                left = tk.Frame(row); left.pack(side="left", fill="x", expand=True)
                t_lbl = tk.Label(left, text=title, font=("Sans", 10, "bold"), anchor="w"); d_lbl = tk.Label(left, text=desc, font=("Sans", 9), anchor="w", justify="left")
                t_lbl.pack(fill="x"); d_lbl.pack(fill="x")
                self.ext_desc_lbls[key] = (d_lbl, desc)
                ebtn = make_pill_btn(row, btn_txt, cb, bg=bgc, fg="#ffffff", hover=hvc, pad_x=12, font=("Sans", 9, "bold"))
                ebtn.pack(side="right", padx=(10, 0))
                self.extra_btns.append(ebtn)
                for w in (card, row, left, t_lbl, d_lbl):
                    w.bind("<Button-1>", lambda e, k=key: self.select_extra(k))
                    w.bind("<Double-Button-1>", lambda e, k=key, fn=cb: None if getattr(self, "_ext_busy", False) else (self.select_extra(k), fn()))
                    w.bind("<Enter>", lambda e, k=key: self._hover_extra_card(k, True))
                    w.bind("<Leave>", lambda e, k=key: self._hover_extra_card(k, False))
                self.extra_cards.append((card, t_lbl, d_lbl)); self.extra_card_map[key] = (card, t_lbl, d_lbl)
    

            self.ext_prog_var = tk.DoubleVar(value=0)
            self.ext_prog_bar = ttk.Progressbar(p, variable=self.ext_prog_var, maximum=100, style="Green.Horizontal.TProgressbar")
            self.ext_prog_bar.pack(fill="x", pady=(26, 2))
            self.ext_status_lbl = tk.Label(p, text=self.tr("GUI_READY","Ready."), font=("Sans", 9), anchor="w")
            self.ext_status_lbl.pack(fill="x")
            self.ext_hint_lbl = tk.Label(p, text="", font=("Sans", 10), anchor="w", justify="left", wraplength=860)
            self.ext_repo_row = tk.Frame(p)
            tk.Label(self.ext_repo_row, text=self.tr("GUI_REPO_PREFIX","💡  Official repository:"), font=("Sans",10)).pack(side="left",padx=(0,6))
            self.ext_repo_lbl = tk.Label(self.ext_repo_row, text="Luden02 / OrbitPS2-Manager", font=("Sans",10,"underline"), fg="#38bdf8", cursor="hand2")
            self.ext_repo_lbl.pack(side="left")
            self.ext_repo_lbl.bind("<Button-1>", lambda e: __import__("webbrowser").open(json.loads((ROOT_DIR/"share/urls.json").read_text()).get(self.selected_extra or "orblin","")))
            self._refresh_extras_hints()
            if not config.IS_PORTABLE:
                self.ext_port_tip = tk.Label(p, text=self.tr("GUI_PORT_TIP", "💡 Want to avoid re-downloading images and tools? Allow Sonda to create sonda-portable-data/ in Settings"), font=("Sans", 11, "bold"), anchor="w", justify="left")
                self.ext_port_tip.pack(fill="x", pady=(10, 4))
    def _paint_extra_card(self, key, hover=False):
            if key not in getattr(self, "extra_card_map", {}): return
            th = self.cfg.get("THEME", "dark"); c = THEMES.get(th, THEMES["dark"])
            card, t_lbl, d_lbl = self.extra_card_map[key]
            sel = (key == getattr(self, "selected_extra", None))
            bg = c["sel"] if sel else c["card"]
            card.configure(bg=bg, highlightthickness=2, highlightbackground=c["btn"] if (sel or hover) else c["border"])
            for sub in card.winfo_children():
                sub.configure(bg=bg)
                for s2 in sub.winfo_children():
                    if s2.winfo_class() in ("Frame", "Canvas"): s2.configure(bg=bg)
            t_lbl.configure(bg=bg, fg="#ffffff" if (sel and th=="dark") else c["fg"])
            d_lbl.configure(bg=bg, fg="#e2e8f0" if (sel and th=="dark") else c["muted"])

    def _hover_extra_card(self, key, on):
            self._paint_extra_card(key, hover=on)

    def select_extra(self, key):
            self.selected_extra = key
            for k in getattr(self, "extra_card_map", {}):
                self._paint_extra_card(k)
            self._refresh_extras_hints()

    def _refresh_extras_hints(self):
            if not hasattr(self, "ext_hint_lbl"): return
            has_lin = bool(list(config.get_paths()["lin"].glob("Orbit*.AppImage")))
            has_lun = bool(list((config.get_paths()["lun"] / "app").glob("*.exe")))
            if hasattr(self, "ext_desc_lbls") and "orbluna" in self.ext_desc_lbls:
                dl_lun, base_lun = self.ext_desc_lbls["orbluna"]
                dl_lun.config(text=f"{base_lun}\n" + self.tr("GUI_EXT_ORBLUNA_MOUNT", "⚠️ Remember to connect/mount the 'nexus' drive before launching.") if has_lun else base_lun)
            sel = getattr(self, "selected_extra", None)
            msg = ""
            if sel == "orblin" and not has_lin:
                msg = self.tr("GUI_EXT_ORBLIN_ISO", "ℹ️ Orbit Linux downloads and runs isolated in: {path} (no system files installed).").format(path=config.get_paths()["lin"])
            elif sel == "orbluna" and not has_lun:
                msg = self.tr("GUI_EXT_ORBLUNA_ISO", "ℹ️ Orbit LUNA installs in its own isolated Wine folder: {path} (requires wine on system).").format(path=config.get_paths()["lun"])
            self.ext_repo_row.pack_forget()
            if msg:
                self.ext_hint_lbl.config(text=msg); self.ext_hint_lbl.pack(fill="x", pady=(6, 2))
            else:
                self.ext_hint_lbl.pack_forget()
            if sel in ("orblin", "orbluna"):
                self.ext_repo_lbl.config(text="Luden02 / OrbitPS2-Manager" if sel=="orblin" else "dnunezx / OrbitPS2-Manager-LUNA-edition", fg="#38bdf8" if self.cfg.get("THEME", "dark")=="dark" else "#0284c7")
                self.ext_repo_row.pack(fill="x", pady=(2, 4))

    def run_art(self):
            def _bg():
                res = subprocess.run([str(ART_BIN)], capture_output=True, text=True)
                out = (res.stdout or res.stderr).strip()
                if out: self.after(0, lambda m=out: self.log("[ART] " + m))
                if res.returncode == 2:
                    self.after(0, lambda: messagebox.askyesno("python3-pil", "python3-pil is required to resize covers.\n\nInstall python3-pil now with apt?") and subprocess.Popen(["x-terminal-emulator", "-e", "bash", "-c", "sudo apt-get update && sudo apt-get install -y python3-pil; read -p 'Enter to close...'"]))
                elif res.returncode != 0:
                    self.after(0, lambda m=out: messagebox.showerror("PSBBN Artwork", m or "Error checking artwork."))
                elif out:
                    self.after(0, lambda m=out: messagebox.showinfo("PSBBN Artwork", m))
            threading.Thread(target=_bg, daemon=True).start()

    def run_notrash(self):
            res = subprocess.run([str(NOTRASH_BIN)], capture_output=True, text=True)
            out = (res.stdout or res.stderr).strip(); self.log(out)
            (messagebox.showinfo if res.returncode == 0 else messagebox.showerror)("Limpieza Nexus", out)

    def _set_ext_busy(self, flag):
            self._ext_busy = flag
            if hasattr(self.app, "_set_busy"): self.app._set_busy(flag)
            for b in getattr(self, "extra_btns", []): b.set_enabled(not flag)
            if flag:
                self.ext_status_lbl.config(text=self.tr("GUI_EXT_LAUNCHING", "⏳ Launching external tool (buttons locked until closed)..."))
            else:
                self.ext_status_lbl.config(text=self.tr("GUI_READY", "Ready."))

    def _launch_and_clean(self, cmd, env=None):
            if getattr(self, "_ext_busy", False): return
            self._set_ext_busy(True)
            def _bg():
                try:
                    subprocess.run(cmd, env=env)
                    if env and 'WINEPREFIX' in env: subprocess.run(['wineserver', '-w'], env=env)
                    self.after(0, lambda: self.ext_status_lbl.config(text=self.tr("GUI_EXT_CLEANING", "🧹 Cleaning temporary files...")))
                    r = subprocess.run([str(NOTRASH_BIN)], capture_output=True, text=True)
                    if r.returncode == 0: self.after(0, lambda: self.log("[NOTRASH] " + r.stdout.strip()))
                    if env and "WINEPREFIX" in env:
                        ndev = next((l.split()[0] for l in subprocess.check_output(["lsblk","-ln","-o","PATH,LABEL"],text=True).splitlines() if len(l.split())==2 and l.split()[1]=="nexus"), "")
                        if ndev and subprocess.run(["findmnt","-n",ndev], capture_output=True).returncode == 0:
                            um = subprocess.run(["udisksctl","unmount","-b",ndev], capture_output=True)
                            msg = "Disco 'nexus' desmontado con seguridad." if um.returncode == 0 else "AVISO: No se pudo desmontar 'nexus' automáticamente."
                            self.after(0, lambda m=msg: messagebox.showinfo("Orbit LUNA", m))
                finally:
                    self.after(0, lambda: self._set_ext_busy(False))
            threading.Thread(target=_bg, daemon=True).start()

    def run_orbit_linux(self):
            bin_dir = config.get_paths()["lin"]; bin_dir.mkdir(parents=True, exist_ok=True); existing = sorted(bin_dir.glob("Orbit*.AppImage"))
            if existing:
                cur = existing[-1]; tag = subprocess.run([str(FETCH_BIN), "--check-tag", "Luden02/OrbitPS2-Manager"], capture_output=True, text=True).stdout.strip()
                if tag and tag.lstrip("v") not in cur.name and messagebox.askyesno("Orbit Linux", f"Nueva versión disponible ({tag}). ¿Actualizar ahora?"):
                    self.ext_prog_var.set(0); self.ext_status_lbl.config(text="Actualizando Orbit Linux..."); threading.Thread(target=self._worker_dl_orbit, args=(bin_dir,), daemon=True).start(); return
                cur.chmod(0o755); self.log(f"[ORBIT] Lanzando {cur}"); self._launch_and_clean([str(cur)]); return
            if not messagebox.askyesno("Orbit Linux", f"¿Descargar la última versión oficial de Luden02/OrbitPS2-Manager en:\n{config.get_paths()['lin']}?"): return
            self.ext_prog_var.set(0); self.ext_status_lbl.config(text="Descargando Orbit Linux...")
            threading.Thread(target=self._worker_dl_orbit, args=(bin_dir,), daemon=True).start()

    def _worker_dl_orbit(self, bin_dir):
            proc = subprocess.Popen([str(FETCH_BIN), "Luden02/OrbitPS2-Manager", ".appimage", str(bin_dir)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            dl_err = ""
            for line in proc.stderr:
                st = line.strip()
                if st.startswith("PROGRESS:"):
                    v = float(st.split(":",1)[1].split("%")[0])
                    self.after(0, lambda val=v: (self.ext_prog_var.set(val), self.ext_status_lbl.config(text=f"Descargando Orbit: {int(val)}%")))
                elif st.startswith("FETCH_ERR:"): dl_err = st.split(":", 1)[1]; self.after(0, lambda m=st: self.log(m))
                elif st: self.after(0, lambda m=st: self.log(m))
            app = proc.stdout.read().strip()
            if proc.wait() == 0 and app:
                for old_f in bin_dir.glob("Orbit*.AppImage"):
                    if str(old_f) != str(app): old_f.unlink(missing_ok=True)
                Path(app).chmod(0o755); self.after(0, lambda: (self.log(f"[ORBIT] Instalado: {app}"), self.ext_prog_var.set(100), self.ext_status_lbl.config(text="Orbit Linux listo."), self._refresh_extras_hints(), self._launch_and_clean([app])))
            else:
                m_orb = self.tr("GUI_ERR_DL_404", "Requested release asset was not found on GitHub.") if "not found" in dl_err else self.tr("GUI_ERR_DL_NET", "Download failed or was interrupted (network error or GitHub unreachable).")
                self.after(0, lambda m=m_orb: (self.ext_status_lbl.config(text=m), messagebox.showerror("Orbit Linux", m)))

    def _prep_wine_luna(self, base, env):
            import json
            pfx = base / "prefix"; dos = pfx / "dosdevices"
            if not (pfx / "system.reg").exists():
                e2 = dict(env, WINEDLLOVERRIDES="mscoree,mshtml=")
                subprocess.run(["wineboot", "--init"], env=e2)
            dev = subprocess.check_output(["lsblk", "-ln", "-o", "PATH,LABEL"], text=True)
            ndev = next((l.split()[0] for l in dev.splitlines() if len(l.split())==2 and l.split()[1]=="nexus"), "")
            if ndev:
                mnt = subprocess.run(["findmnt", "-n", "-o", "TARGET", ndev], capture_output=True, text=True).stdout.strip()
                if not mnt:
                    subprocess.run(["udisksctl", "mount", "-b", ndev], capture_output=True)
                    mnt = subprocess.run(["findmnt", "-n", "-o", "TARGET", ndev], capture_output=True, text=True).stdout.strip()
                if mnt and dos.exists():
                    Path(mnt, "VCD").mkdir(exist_ok=True)
                    Path(mnt, ".windows-label").write_text("nexus\n")
                    dos.joinpath("n:").unlink(missing_ok=True); dos.joinpath("n:").symlink_to(mnt)
                    for app_name in ("orbitps2-manager-luna-edition", "nexus-manager"):
                        cfg_d = pfx / f"drive_c/users/{os.environ.get('USER','user')}/AppData/Roaming/{app_name}"
                        cfg_d.mkdir(parents=True, exist_ok=True)
                        (cfg_d / "settings.json").write_text(json.dumps({"autoReconnect": True, "theme": "orbitps2", "lastDirectory": "N:\\"}, indent=2))

    def run_orbit_luna(self):
            import shutil
            if not shutil.which("wine"):
                if messagebox.askyesno("Dependencia faltante: Wine", "Orbit Luna requiere 'wine' instalado en Linux.\n\n¿Instalar wine ahora con apt?"):
                    subprocess.Popen(["x-terminal-emulator", "-e", "bash", "-c", "sudo apt-get update && sudo apt-get install -y wine wine64; read -p 'Enter para cerrar...'"])
                return
            base = config.get_paths()["lun"]; exes = sorted((base / "app").glob("*.exe"))
            env = dict(os.environ, WINEARCH="win64", WINEPREFIX=str(base / "prefix"), WINEDEBUG="-all")
            if exes:
                ndev = next((l.split()[0] for l in subprocess.check_output(["lsblk","-ln","-o","PATH,LABEL"],text=True).splitlines() if len(l.split())==2 and l.split()[1]=="nexus"), "")
                if not ndev:
                    messagebox.showwarning("Drive 'nexus' Not Found", "Conecta primero tu disco PSBBN Nexus ('nexus') antes de lanzar Orbit LUNA."); return
                tag = subprocess.run([str(FETCH_BIN), "--check-tag", "dnunezx/OrbitPS2-Manager-LUNA-edition"], capture_output=True, text=True).stdout.strip()
                ver_f = base / ".last_tag"
                if tag and (not ver_f.exists() or ver_f.read_text().strip() != tag) and messagebox.askyesno("Orbit Luna", f"Nueva versión disponible ({tag}). ¿Actualizar ahora?"):
                    self.ext_prog_var.set(0); self.ext_status_lbl.config(text="Actualizando Orbit Luna..."); threading.Thread(target=self._worker_dl_luna, args=(base, env, tag), daemon=True).start(); return
                self.log(f"[ORBIT LUNA] Lanzando {exes[0]}"); (self._prep_wine_luna(base, env), self._launch_and_clean(["wine", str(exes[0]), "--no-sandbox", "--disable-gpu"], env=env)); return
            if not messagebox.askyesno("Orbit Luna", f"¿Descargar e instalar Orbit LUNA (Wine) en:\n{config.get_paths()['lun']}?"): return
            tag0 = subprocess.run([str(FETCH_BIN), "--check-tag", "dnunezx/OrbitPS2-Manager-LUNA-edition"], capture_output=True, text=True).stdout.strip()
            self.ext_prog_var.set(0); self.ext_status_lbl.config(text="Descargando Orbit Luna...")
            threading.Thread(target=self._worker_dl_luna, args=(base, env, tag0), daemon=True).start()

    def _worker_dl_luna(self, base, env, tag=""):
            import zipfile
            proc = subprocess.Popen([str(FETCH_BIN), "dnunezx/OrbitPS2-Manager-LUNA-edition", "win-x64-portable.zip", str(base / "dl")], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for line in proc.stderr:
                st = line.strip()
                if st.startswith("PROGRESS:"):
                    v = float(st.split(":",1)[1].split("%")[0])
                    self.after(0, lambda val=v: (self.ext_prog_var.set(val), self.ext_status_lbl.config(text=f"Descargando Orbit Luna: {int(val)}%")))
            zpath = proc.stdout.read().strip()
            if proc.wait() != 0 or not zpath:
                self.after(0, lambda: messagebox.showerror("Orbit Luna", "No se pudo descargar Orbit LUNA.")); return
            app_dir = base / "app"; app_dir.mkdir(parents=True, exist_ok=True)
            base_r = app_dir.resolve()
            with zipfile.ZipFile(zpath) as zf:
                for m in zf.namelist():
                    if not (base_r / m).resolve().is_relative_to(base_r):
                        raise RuntimeError(f"Unsafe zip path: {m}")
                zf.extractall(app_dir)
            if tag: (base / ".last_tag").write_text(tag)
            exes = sorted(app_dir.glob("*.exe"))
            if exes: self.after(0, lambda: (self.ext_prog_var.set(100), self.ext_status_lbl.config(text="Orbit Luna listo."), self._refresh_extras_hints(), (self._prep_wine_luna(base, env), self._launch_and_clean(["wine", str(exes[0]), "--no-sandbox", "--disable-gpu"], env=env))))

    def _refresh_ext_drives(self):
            if not hasattr(self, "ext_drive_menu"): return
            drives = scan_drives()
            menu = self.ext_drive_menu["menu"]; menu.delete(0, "end")
            for d in drives:
                menu.add_command(label=d, command=lambda v=d: self.ext_drive_var.set(v))
            self.ext_drive_var.set(next((d for d in drives if "[LIBRE]" in d), drives[0] if drives else "No drives detected"))

    def _pick_target_dev(self, title):
            if (self.ext_drive_var.get() or "").startswith("Scanning"):
                self._refresh_ext_drives()
            sel = (self.ext_drive_var.get() or "").strip()
            if not sel or sel.startswith("No drives") or "[SO PROTEGIDO]" in sel:
                messagebox.showwarning(title, "Select a valid free drive ([LIBRE]) in the ExtraLab dropdown first.")
                return ""
            return sel.split()[0].strip()

    def _toggle_extlab_opts(self):
            self._refresh_ext_drives()
            if self.extlab_opts.winfo_ismapped():
                self.extlab_opts.pack_forget()
            else:
                self.extlab_opts.pack(fill="x", pady=(8, 4), before=self.ext_prog_bar); self.ent_tpl_name.focus_set()
                self.apply_theme(self.cfg.get("THEME", "dark"))

    def run_save_template(self, use_disk=False):
            target = self._pick_target_dev("ExtraLab — Select Drive") if use_disk else filedialog.askopenfilename(title="Select PSBBN Image", filetypes=[("Disk Images", "*.img"), ("All files", "*.*")])
            if not target: return
            tpl_name = (self.ent_tpl_name.get() or "").strip() or (Path(target).stem if not use_disk else "nexus-disk-tpl")
            self.extlab_opts.pack_forget()
            tpl_dir = config.get_paths()["cfg"] / "templates"; tpl_dir.mkdir(parents=True, exist_ok=True)
            if not messagebox.askokcancel(self.tr("GUI_EXTLAB_EMPTY_T", "Empty Folders Expected"), self.tr("GUI_EXTLAB_EMPTY_M", "ℹ️ Sonda expects EMPTY folders in Partition 3.\n\nOnly the empty folder tree will be saved in the template; any existing files inside will be ignored.").replace("\\n", "\n")):
                return
            if (tpl_dir / f"{tpl_name}.json").exists() and not messagebox.askyesno("Template Exists", f"Template '{tpl_name}.json' already exists.\n\nOverwrite it?"):
                return
            exlab = ROOT_DIR / "lib" / "exfatlab.sh"
            self.ext_status_lbl.config(text=f"Scanning exFAT structure for '{tpl_name}'...")
            cmd_str = f"sudo {shlex.quote(str(exlab))} --scan {shlex.quote(target)} --name {shlex.quote(tpl_name)} --templates-dir {shlex.quote(str(tpl_dir))}; ec=$?; echo; read -p '[DEV_MODE] Press Enter to close terminal...'; exit $ec"
            self.log(f"[EXTRALAB-EXEC] {cmd_str}")
            def _post_scan(rc):
                self.ext_status_lbl.config(text="Template saved locally." if rc == 0 else f"Scan failed (code {rc}).")
                jf = tpl_dir / f"{tpl_name}.json"
                if rc == 0 and jf.exists():
                    ne = json.loads(jf.read_text(encoding="utf-8")).get("exfat", {}).get("non_empty_detected", [])
                    if ne:
                        messagebox.showwarning(self.tr("GUI_EXTLAB_NONEMPTY_T", "Hey, this folder is not empty!"), self.tr("GUI_EXTLAB_NONEMPTY_M", "Folders with files were detected:\n{folders}\n\nSonda expects empty folders: only the directory tree was saved.").replace("\\n", "\n").format(folders="• " + "\n• ".join(ne[:6])))
            def _bg():
                rc = subprocess.run(["x-terminal-emulator", "-e", "bash", "-c", cmd_str]).returncode
                self.after(0, lambda: _post_scan(rc))
            threading.Thread(target=_bg, daemon=True).start()

    def run_export_profile(self):
            tpl_dir = config.get_paths()["cfg"] / "templates"; tpl_dir.mkdir(parents=True, exist_ok=True)
            tpl_json = filedialog.askopenfilename(initialdir=str(tpl_dir), title="Select Scanned Template (.json)", filetypes=[("JSON Templates", "*.json"), ("All files", "*.*")])
            if not tpl_json: return
            d = json.loads(Path(tpl_json).read_text(encoding="utf-8"))
            pid = "".join(c for c in d.get("name", "custom").lower() if c.isalnum() or c in "-_") or "custom"
            title = simpledialog.askstring("Official Profile Title", "Display title for Nexus Sonda card:", initialvalue=f"PSBBN {pid.capitalize()}", parent=self)
            if not title: return
            repo = simpledialog.askstring("GitHub Repository (Optional)", "GitHub repo (owner/repo) or leave empty:", initialvalue="", parent=self)
            if repo is None: return
            prof = {
                "id": pid,
                "title": title.strip(),
                "repo": repo.strip(),
                "editions": [{"id": "Official", "label": "Official Release"}],
                "exfat": {
                    "label": d.get("exfat", {}).get("label", "nexus"),
                    "cluster_bytes": d.get("exfat", {}).get("cluster_bytes", 32768),
                    "folders": d.get("exfat", {}).get("folders", [])
                },
                "partition3": d.get("partition3", {}),
                "system_sha256": d.get("hashes", {}).get("system_sha256", "")
            }
            out_prof = tpl_dir / f"{pid}-official-profile.json"
            txt = json.dumps(prof, indent=2) + "\n"
            out_prof.write_text(txt, encoding="utf-8")
            self.clipboard_clear(); self.clipboard_append(txt)
            self.log(f"[EXTRALAB] Official profile exported & copied to clipboard: {out_prof}")
            ne_exp = d.get("exfat", {}).get("non_empty_detected", [])
            warn_exp = "\n" + self.tr("GUI_EXTLAB_EXP_WARN", "⚠️ Hey, it was not empty! Files ignored in: {folders}").format(folders=", ".join(ne_exp[:4])) + "\n" if ne_exp else ""
            messagebox.showinfo("Official Profile Ready", f"Exported to:\n{out_prof}\n\n{self.tr('GUI_EXTLAB_EXP_NOTE', '📁 Note: Profile includes EMPTY folders only ({count} folders).').format(count=len(prof['exfat']['folders']))}{warn_exp}\n✅ JSON copied to clipboard!\nDrop this file into share/profiles/{pid}.json or share it to add native support.")

    def run_rebuild_exfat(self):
            self.log("[EXTRALAB] Opening template selector for exFAT rebuild...")
            if not self.extlab_opts.winfo_ismapped(): self._toggle_extlab_opts()
            tpl_dir = config.get_paths()["cfg"] / "templates"; tpl_dir.mkdir(parents=True, exist_ok=True)
            tpl_json = filedialog.askopenfilename(initialdir=str(tpl_dir), title="Select Local Template (.json)", filetypes=[("JSON Templates", "*.json"), ("All files", "*.*")])
            if not tpl_json: return
            dev = self._pick_target_dev("ExtraLab — Rebuild exFAT")
            if not dev: return
            if not messagebox.askyesno("Confirm exFAT Rebuild", f"⚠️ This will wipe and rebuild Partition 3 (exFAT) on {dev} using:\n{Path(tpl_json).name}\n\nAPA system partitions remain untouched. Continue?"):
                return
            exlab = ROOT_DIR / "lib" / "exfatlab.sh"
            self.ext_status_lbl.config(text=f"Rebuilding & expanding exFAT on {dev}...")
            cmd_str = f"sudo {shlex.quote(str(exlab))} --rebuild-exfat {shlex.quote(dev)} --template {shlex.quote(tpl_json)} --confirm; ec=$?; echo; read -p '[DEV_MODE] Press Enter to close terminal...'; exit $ec"
            self.log(f"[EXTRALAB-EXEC] {cmd_str}")
            def _bg():
                rc = subprocess.run(["x-terminal-emulator", "-e", "bash", "-c", cmd_str]).returncode
                self.after(0, lambda: self.ext_status_lbl.config(text="exFAT rebuilt & expanded." if rc == 0 else f"Rebuild failed (code {rc})."))
            threading.Thread(target=_bg, daemon=True).start()

    def _ask_experimental_yes(self, title, msg, cb):
            dlg = tk.Toplevel(self.app)
            dlg.title(title)
            dlg.resizable(False, False)
            dlg.transient(self.app)
            dlg.configure(bg="#451a03", padx=18, pady=14, highlightbackground="#f59e0b", highlightthickness=2)
            tk.Label(dlg, text=msg, fg="#fef3c7", bg="#451a03", font=("Sans", 10, "bold"), anchor="w", justify="left", wraplength=460).pack(fill="x", pady=(0, 12))
            cr = tk.Frame(dlg, bg="#451a03"); cr.pack(fill="x")
            tk.Label(cr, text="👉 Escribe YES para continuar bajo tu cuenta:", fg="#fbbf24", bg="#451a03", font=("Sans", 10, "bold")).pack(side="left", padx=(0, 8))
            ent = tk.Entry(cr, font=("Monospace", 11, "bold"), width=8, justify="center", bg="#fffbeb", fg="#451a03", insertbackground="#451a03", relief="solid", bd=2)
            ent.pack(side="left", padx=(0, 10))
            def _go(event=None):
                if ent.get().strip() == "YES":
                    dlg.destroy()
                    cb()
            btn_ok = tk.Button(cr, text="Continuar", state="disabled", bg="#d97706", fg="#ffffff", font=("Sans", 9, "bold"), padx=10, pady=3, command=_go)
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

    def run_iris_diag(self):
            self._ask_experimental_yes(
                "🔭 Iris Diagnostics & Recovery — AVISO EXPERIMENTAL",
                "⚠️ FUNCIÓN EXPERIMENTAL — POR TU CUENTA Y RIESGO:\n\nEstás accediendo al inspector estructural APA y herramientas de diagnóstico experimental de Iris. La lectura de sectores y cualquier reparación de cabecera (__mbr APA) se realizan bajo tu exclusiva responsabilidad.\n\nConfirma que has leído este aviso escribiendo YES.",
                self._start_iris_diag
            )

    def _start_iris_diag(self):
            c = THEMES.get(self.cfg.get("THEME", "dark"), THEMES["dark"])
            pick = tk.Toplevel(self.app)
            pick.title("🔭 Iris Diagnostics — Seleccionar Objetivo")
            pick.resizable(False, False)
            pick.transient(self.app)
            pick.configure(bg=c["bg"], padx=16, pady=14)
            tk.Label(pick, text="Selecciona una unidad PSBBN/externa o una imagen local para auditar:", bg=c["bg"], fg=c["fg"], font=("Sans", 10, "bold")).pack(anchor="w", pady=(0, 8))
            row = tk.Frame(pick, bg=c["bg"]); row.pack(fill="x", pady=(0, 12))
            d_var = tk.StringVar(value="Escaneando unidades...")
            d_menu = tk.OptionMenu(row, d_var, "")
            d_menu.config(font=("Sans", 9), relief="flat", bd=1, highlightthickness=1, padx=8, pady=3, anchor="w", width=44)
            d_menu.pack(side="left", fill="x", expand=True, padx=(0, 6))
            def _reload():
                d_var.set("Escaneando unidades...")
                def _w():
                    ds = [x.replace("[LIBRE]", "[UNIDAD / PSBBN]") for x in scan_drives()]
                    def _ui():
                        if not pick.winfo_exists(): return
                        m = d_menu["menu"]; m.delete(0, "end")
                        for item in ds:
                            m.add_command(label=item, command=lambda v=item: d_var.set(v))
                        d_var.set(next((x for x in ds if "[UNIDAD / PSBBN]" in x), ds[0] if ds else "No drives detected"))
                    self.after(0, _ui)
                threading.Thread(target=_w, daemon=True).start()
            make_pill_btn(row, "↻", _reload, bg="#334155", fg="#f8fafc", hover="#475569", pad_x=8, font=("Sans", 9, "bold")).pack(side="left")
            bf = tk.Frame(pick, bg=c["bg"]); bf.pack(fill="x")
            chosen = [""]
            def _go_disk():
                sel = (d_var.get() or "").strip()
                if not sel or sel.startswith("Escaneando") or sel.startswith("No drives"):
                    messagebox.showwarning("Iris Diagnostics", "Selecciona una unidad válida.", parent=pick); return
                if "[SO PROTEGIDO]" in sel:
                    messagebox.showerror("Unidad Protegida", "Esta unidad contiene un Sistema Operativo activo y está protegida.", parent=pick); return
                chosen[0] = sel.split()[0].strip()
                pick.destroy()
            def _go_img():
                pick.grab_release()
                pick.destroy()
                fp = pick_file("Seleccionar imagen PSBBN", ("*.img", "*.xz", "*.zip", "*.7z", "*.gz"), "Imágenes PSBBN")
                if fp:
                    chosen[0] = fp
            make_pill_btn(bf, "🔭 Inspeccionar Unidad", _go_disk, bg="#d97706", fg="#ffffff", hover="#b45309", pad_x=10, font=("Sans", 9, "bold")).pack(side="left")
            make_pill_btn(bf, "💿 Inspeccionar Imagen Local", _go_img, bg="#2563eb", fg="#ffffff", hover="#1d4ed8", pad_x=10, font=("Sans", 9, "bold")).pack(side="left", padx=(8, 0))
            make_pill_btn(bf, "Cancelar", pick.destroy, bg="#334155", fg="#ffffff", hover="#475569", pad_x=10, font=("Sans", 9, "bold")).pack(side="right")
            _reload()
            pick.update_idletasks()
            px = self.app.winfo_rootx() + max(0, (self.app.winfo_width() - pick.winfo_width()) // 2)
            py = self.app.winfo_rooty() + max(0, (self.app.winfo_height() - pick.winfo_height()) // 2)
            pick.geometry(f"+{px}+{py}")
            pick.grab_set()
            self.app.wait_window(pick)
            target = chosen[0]
            if not target: return
            pw = None
            if target.startswith("/dev/"):
                pw = prompt_sudo_password(self.app, self.tr("GUI_SUDO_PROMPT", "Administrator privileges (sudo) are required to inspect {dev}. Enter your user password:").format(dev=target))
                if pw is None: return
            self.ext_prog_bar.config(mode="indeterminate")
            self.ext_prog_bar.start(45)
            self.ext_status_lbl.config(text=f"🔭 Iris analizando {Path(target).name}...")
            def _bg():
                import sys
                iris_bin = ROOT_DIR / "lib" / "iris.py"
                cmd = [sys.executable, str(iris_bin), "--inspect", "--json", target]
                try:
                    if target.startswith("/dev/"):
                        if pw:
                            res = subprocess.run(["sudo", "-S", "-p", ""] + cmd, input=pw + "\n", capture_output=True, text=True, timeout=30, start_new_session=True)
                        else:
                            res = subprocess.run(["sudo", "-n"] + cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30, start_new_session=True)
                        out, err, rc = res.stdout, res.stderr, res.returncode
                    else:
                        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                        out, err, rc = res.stdout, res.stderr, res.returncode
                except Exception as ex:
                    out, err, rc = "", str(ex), 1
                self.after(0, lambda: self._show_iris_dialog(target, rc, out, err))
            threading.Thread(target=_bg, daemon=True).start()

    def _show_iris_dialog(self, target, rc, out, err):
            self.ext_prog_bar.stop()
            self.ext_prog_bar.config(mode="determinate")
            self.ext_prog_var.set(0)
            self.ext_status_lbl.config(text=self.tr("GUI_READY", "Ready."))
            if rc != 0:
                try:
                    m_ir = json.loads(out).get("message") or err or out
                except Exception:
                    m_ir = err or out or "Error al inspeccionar el objetivo."
                messagebox.showerror("Iris Diagnostics", str(m_ir).strip()); return
            try: data = json.loads(out)
            except Exception:
                messagebox.showerror("Iris Diagnostics", out or "Salida inválida de Iris."); return
            c = THEMES.get(self.cfg.get("THEME", "dark"), THEMES["dark"])
            dlg = tk.Toplevel(self.app); dlg.title("Iris Diagnostics & Recovery [EXPERIMENTAL]"); dlg.transient(self.app); dlg.configure(bg=c["bg"], padx=16, pady=14)
            tk.Label(dlg, text=f"🔭  {Path(target).name}", bg=c["bg"], fg=c["fg"], font=("Sans", 11, "bold")).pack(anchor="w", pady=(0, 6))
            info = (f"• Arquitectura: {data.get('architecture', 'unknown')}\n"
                    f"• Perfil detectado: {data.get('profile', 'unknown')}\n"
                    f"• Particiones APA: {data.get('apa_partitions_count', 0)}\n"
                    f"• Checksum APA Sector 0: {data.get('checksum_status', 'unknown')} ({data.get('stored', '-')})")
            is_dark = (self.cfg.get("THEME", "dark") == "dark")
            tk.Label(dlg, text=info, bg=c["card"], fg=c["fg"], font=("Monospace", 9), justify="left", anchor="w", padx=12, pady=10).pack(fill="x", pady=(0, 8))
            cstat = data.get("checksum_status", "unknown")
            if cstat == "valid":
                st_txt, st_bg, st_fg = "✔  Checksum APA válido — Cabecera de arranque íntegra", ("#052e16" if is_dark else "#dcfce7"), ("#4ade80" if is_dark else "#166534")
            elif cstat == "invalid":
                st_txt, st_bg, st_fg = "✖  Checksum APA inválido — Cabecera dañada o desincronizada", ("#450a0a" if is_dark else "#fee2e2"), ("#f87171" if is_dark else "#991b1b")
            else:
                st_txt, st_bg, st_fg = "ℹ️  Sin firma APA estándar detectada en Sector 0", c["card"], c["muted"]
            tk.Label(dlg, text=st_txt, bg=st_bg, fg=st_fg, font=("Sans", 9, "bold"), anchor="w", padx=10, pady=6).pack(fill="x", pady=(0, 8))
            tk.Label(dlg, text="⚠️ DISCLAIMER [MUY EXPERIMENTAL]: La reparación del Sector 0 (__mbr APA) modifica sectores críticos de arranque de PS2. Úsalo solo en discos PSBBN compatibles.", bg="#451a03" if is_dark else "#fef3c7", fg="#fbbf24" if is_dark else "#92400e", font=("Sans", 9, "bold"), wraplength=480, justify="left", padx=10, pady=8).pack(fill="x", pady=(0, 10))
            bf = tk.Frame(dlg, bg=c["bg"]); bf.pack(fill="x")
            def _save_json():
                fp = filedialog.asksaveasfilename(parent=dlg, title="Guardar informe Iris", defaultextension=".json", initialfile=f"iris-{Path(target).stem}.json", filetypes=[("JSON", "*.json")])
                if fp:
                    Path(fp).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
                    messagebox.showinfo("Iris Diagnostics", f"Informe guardado en:\n{fp}", parent=dlg)
            make_pill_btn(bf, "📥 Guardar JSON", _save_json, bg="#2563eb", fg="#ffffff", hover="#1d4ed8", pad_x=10, font=("Sans", 9, "bold")).pack(side="left")
            if target.startswith("/dev/"):
                rep_btn = make_pill_btn(bf, "🩹 Reparar Checksum APA", lambda: self._repair_apa_with_backup(dlg, target, data.get("profile", "auto")), bg="#d97706", fg="#ffffff", hover="#b45309", pad_x=10, font=("Sans", 9, "bold"))
                rep_btn.pack(side="left", padx=(8, 0))
                rep_btn.set_enabled(data.get("checksum_status") == "invalid")
            make_pill_btn(bf, "Cerrar", dlg.destroy, bg="#334155", fg="#ffffff", hover="#475569", pad_x=10, font=("Sans", 9, "bold")).pack(side="right")

    def _repair_apa_with_backup(self, parent_dlg, dev, prof):
            if not messagebox.askyesno("⚠️ Confirmar Recovery Experimental", f"Se guardará una copia de seguridad de los primeros 512 bytes (Sector 0) de {dev} y después se recalculará el checksum APA.\n\n¿Deseas continuar bajo tu responsabilidad?", parent=parent_dlg):
                return
            pw = prompt_sudo_password(parent_dlg, f"Iris Recovery ({dev})")
            if pw is None: return
            bdir = config.get_paths()["cfg"] / "sector0-backups"; bdir.mkdir(parents=True, exist_ok=True)
            ts = __import__("datetime").datetime.now().strftime("%Y%m%d-%H%M%S")
            bfile = bdir / f"sector0-{Path(dev).name}-{ts}.bin"
            p_bak = popen_elevated(["dd", f"if={dev}", f"of={bfile}", "bs=512", "count=1", "status=none"], pw)
            if p_bak.wait() != 0 or not bfile.is_file() or bfile.stat().st_size != 512:
                messagebox.showerror("Iris Recovery", "No se pudo respaldar el Sector 0. Operación abortada sin tocar el disco.", parent=parent_dlg); return
            cmd_fix = ["python3", str(ROOT_DIR / "lib" / "iris.py"), "--fix-checksum", "--json", dev]
            if prof in ("nexus", "definitive"):
                cmd_fix[3:3] = ["--profile", prof]
            p_fix = popen_elevated(cmd_fix, pw)
            out, err = p_fix.communicate()
            if p_fix.returncode == 0:
                self.log(f"[IRIS-RECOVERY] Backup={bfile} | {out.strip()}")
                messagebox.showinfo("Iris Recovery OK", f"Checksum APA reparado correctamente.\n\nCopia del Sector 0 original guardada en:\n{bfile}", parent=parent_dlg)
            else:
                try:
                    msg_err = json.loads(out).get("message") or err or out
                except Exception:
                    msg_err = err or out or "Fallo al reparar checksum."
                messagebox.showerror("Iris Recovery Error", str(msg_err).strip(), parent=parent_dlg)
