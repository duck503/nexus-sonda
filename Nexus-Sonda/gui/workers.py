#!/usr/bin/env python3
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox
import config as _cfg
from worker_safety import run_safely, ask_in_main

_TR = None
def set_translator(fn):
    """The app registers its translator (tr) for the helpers of this module that have no access to the tab."""
    global _TR
    _TR = fn
def _t(key, default, **kw):
    txt = _TR(key, default) if _TR else default
    return txt.format(**kw) if kw else txt

IS_WINDOWS = (os.name == "nt")

def is_admin_user() -> bool:
    if IS_WINDOWS:
        import ctypes
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return hasattr(os, "geteuid") and os.geteuid() == 0

def relaunch_as_admin_windows() -> bool:
    if not IS_WINDOWS:
        return False
    import ctypes
    try:
        params = subprocess.list2cmdline([os.path.abspath(sys.argv[0]), *sys.argv[1:]])
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
        return rc > 32
    except Exception:
        return False

TERM_CANDIDATES = [
    ("x-terminal-emulator", "-e"),
    ("gnome-terminal", "--"),
    ("konsole", "-e"),
    ("xfce4-terminal", "-e"),
    ("mate-terminal", "-e"),
    ("kitty", ""),
    ("alacritty", "-e"),
    ("xterm", "-e"),
]

def find_terminal():
    for term, flag in TERM_CANDIDATES:
        path = shutil.which(term)
        if path:
            return (path, flag)
    return None

def open_terminal(cmd_list, env=None, dev_mode=False, log_fn=None, parent=None):
    found = find_terminal()
    if not found:
        msg = _t("GUI_NO_TERM_M", "No compatible terminal emulator was found (gnome-terminal, konsole, xfce4-terminal, xterm...).\n\nInstall one (e.g. sudo apt install xterm) and try again.")
        if dev_mode and log_fn:
            log_fn(f"[TERM-WARN] {msg.splitlines()[0]}")
        messagebox.showerror(_t("GUI_NO_TERM_T", "Terminal not found"), msg, parent=parent)
        return None
    term_bin, flag = found
    full_cmd = [term_bin] + ([flag] if flag else []) + cmd_list
    if dev_mode and log_fn:
        log_fn(f"[TERM] Usando {Path(term_bin).name}: {' '.join(cmd_list)}")
    return subprocess.Popen(full_cmd, env=env)

def scan_drives() -> list:
    raw = subprocess.check_output(["lsblk", "-b", "-J", "-d", "-o", "PATH,SIZE,MODEL"], text=True)
    raw_h = subprocess.check_output(["lsblk", "-J", "-d", "-o", "PATH,SIZE,MODEL"], text=True)
    h_map = {x["path"]: x.get("size", "") for x in json.loads(raw_h).get("blockdevices", [])}
    items = []
    for d in json.loads(raw).get("blockdevices", []):
        path = d.get("path", "")
        if any(x in path for x in ("/loop", "/ram", "/sr")):
            continue
        if int(d.get("size") or 0) <= 0:
            continue
        size_str = h_map.get(path, d.get("size", ""))
        chk = subprocess.run([str(OSDETECT_BIN), "--json", path], stdin=subprocess.DEVNULL, capture_output=True, text=True, start_new_session=True)
        tag = _cfg.TAG_FREE if chk.returncode == 0 else _cfg.TAG_PROTECTED
        items.append(f"{path}  ({size_str})  {(d.get('model') or 'Disk').strip()[:24]}  {tag}")
    return items

def check_disk_fit(img: str, dev: str, parent=None) -> bool:
    import zipfile
    p_img = Path(img)
    img_sz = p_img.stat().st_size
    if zipfile.is_zipfile(p_img):
        try:
            with zipfile.ZipFile(p_img) as zf:
                img_sz = next((zi.file_size for zi in zf.infolist() if zi.filename.lower().endswith(".img") and not zi.is_dir()), img_sz)
        except Exception:
            pass
    _lib = str(Path(__file__).resolve().parent.parent / "lib")
    if _lib not in sys.path:
        sys.path.insert(0, _lib)
    dev_sz = 0
    if not IS_WINDOWS and dev.startswith("/dev/"):
        sys_sz = Path("/sys/block") / Path(dev).name / "size"
        if sys_sz.is_file():
            dev_sz = int(sys_sz.read_text().strip() or 0) * 512
    if dev_sz <= 0:
        from ssr import open_raw_device as _open_raw
        with _open_raw(dev, write=False) as _rd:
            dev_sz = int(_rd.size_bytes or 0)
    if dev_sz <= 0:
        messagebox.showerror(_t("GUI_NO_MEDIA_T", "No media detected"), _t("GUI_NO_MEDIA_M", "Drive {dev} has no disk or card inserted (0 bytes). Press Refresh.", dev=dev), parent=parent)
        return False
    if img_sz > dev_sz:
        messagebox.showerror(_t("GUI_TOO_SMALL_T", "Drive too small"), _t("GUI_TOO_SMALL_M", "The image ({img:.2f} GB) is larger than the target drive ({dev:.2f} GB).", img=img_sz / (1024**3), dev=dev_sz / (1024**3)), parent=parent)
        return False
    return True

def prompt_sudo_password(parent, reason="Administrator authorization required"):
    if IS_WINDOWS:
        if is_admin_user():
            return ""
        if messagebox.askyesno("Administrator Required", reason + "\n\nRestart Nexus Sonda as Administrator (UAC)?", parent=parent):
            if relaunch_as_admin_windows():
                os._exit(0)
        return None
    if os.geteuid() == 0:
        return ""
    if subprocess.run(["sudo", "-n", "true"], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        return ""
    res = [None]
    dlg = tk.Toplevel(parent)
    dlg.title("Nexus Sonda — Sudo")
    dlg.resizable(False, False)
    dlg.transient(parent)
    from config import THEMES, load_cfg
    th = THEMES.get(load_cfg().get("THEME", "dark"), THEMES["dark"])
    bg, fg, card = th["bg"], th["fg"], th["card"]
    dlg.configure(bg=bg, padx=24, pady=20)
    tk.Label(dlg, text="🔐  " + reason, bg=bg, fg=fg, font=("Sans", 11, "bold"), wraplength=460, justify="left").pack(anchor="w", pady=(0, 10))
    err_lbl = tk.Label(dlg, text="", bg=bg, fg="#f87171", font=("Sans", 10, "bold"))
    err_lbl.pack(anchor="w", pady=(0, 6))
    row_pw = tk.Frame(dlg, bg=bg)
    row_pw.pack(fill="x", pady=(0, 16))
    ent = tk.Entry(row_pw, show="•", font=("Sans", 13), width=30, bg=card, fg=fg, insertbackground=fg, relief="solid", bd=1)
    ent.pack(side="left", fill="x", expand=True, ipady=4)
    shown = [False]
    def _toggle_pw():
        shown[0] = not shown[0]
        ent.config(show="" if shown[0] else "•")
        eye_btn.config(text="🙈" if shown[0] else "👁️")
    eye_btn = tk.Button(row_pw, text="👁️", bg=card, fg=fg, font=("Sans", 12), padx=10, relief="solid", bd=1, cursor="hand2", command=_toggle_pw)
    eye_btn.pack(side="left", padx=(6, 0), ipady=2)
    tries = [0]
    def _ok(event=None):
        pw = ent.get()
        if not pw:
            return
        chk = subprocess.run(["sudo", "-S", "-p", "", "-v"], input=pw + "\n", text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if chk.returncode == 0:
            res[0] = pw
            dlg.destroy()
        else:
            tries[0] += 1
            ent.delete(0, "end")
            if tries[0] >= 3:
                dlg.destroy()
            else:
                err_lbl.config(text=f"Incorrect password ({tries[0]}/3)")
    bf = tk.Frame(dlg, bg=bg); bf.pack(fill="x")
    tk.Button(bf, text="OK", bg="#2563eb", fg="#ffffff", font=("Sans", 10, "bold"), padx=18, pady=6, cursor="hand2", command=_ok).pack(side="right")
    tk.Button(bf, text=_t("GUI_CANCEL", "Cancel"), bg="#334155", fg="#ffffff", font=("Sans", 10), padx=14, pady=6, cursor="hand2", command=dlg.destroy).pack(side="right", padx=(0, 10))
    ent.bind("<Return>", _ok)
    dlg.bind("<Escape>", lambda e: dlg.destroy())
    dlg.update_idletasks()
    w, h = dlg.winfo_reqwidth(), dlg.winfo_reqheight()
    px = parent.winfo_rootx() + max(0, (parent.winfo_width() - w) // 2)
    py = parent.winfo_rooty() + max(0, (parent.winfo_height() - h) // 2)
    dlg.geometry(f"{w}x{h}+{px}+{py}")
    dlg.grab_set()
    ent.focus_force()
    parent.wait_window(dlg)
    return res[0]

def popen_elevated(cmd_list, password=None):
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    if IS_WINDOWS:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return subprocess.Popen(cmd_list, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1, env=env, creationflags=flags)
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return subprocess.Popen(cmd_list, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1, env=env)
    if password:
        proc = subprocess.Popen(["sudo", "--preserve-env=PYTHONUNBUFFERED", "-S", "-p", ""] + cmd_list, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1, env=env)
        try:
            proc.stdin.write(password + "\n")
            proc.stdin.flush()
            proc.stdin.close()
        except Exception:
            pass
        return proc
    return subprocess.Popen(["sudo", "--preserve-env=PYTHONUNBUFFERED", "-n"] + cmd_list, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1, env=env)

def pick_file(title=None, patterns=("*.img", "*.xz", "*.zip", "*.7z", "*.gz"), label="PSBBN Images"):
    from tkinter import filedialog
    title = title or _t("GUI_SELECT_FILE", "Select file")
    pat_str = " ".join(patterns)
    if shutil.which("zenity"):
        cmd = ["zenity", "--file-selection", f"--title={title}", f"--file-filter={label} ({pat_str}) | {pat_str}", "--file-filter=All files | *"]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
        if r.returncode in (1, 5):
            return ""
    if shutil.which("kdialog"):
        r = subprocess.run(["kdialog", "--getopenfilename", str(Path.home()), f"{label} ({pat_str})"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
        if r.returncode == 1:
            return ""
    return filedialog.askopenfilename(title=title, filetypes=[(label, pat_str), ("All", "*.*")]) or ""

def extract_hybrid_archive(img: str) -> tuple[str, str]:
    """Extract a COMPRESSED HYBRID image (zip, xz, 7z, tar.gz) into a temporary directory next to the file (or in SONDA_TMPDIR)
    so that Iris can look at its exFAT. Returns (path_of_img, temporary_directory). If anything fails, it deletes the temporary and re-raises."""
    import tempfile, zipfile
    _lib = str(Path(__file__).resolve().parent.parent / "lib")
    if _lib not in sys.path:
        sys.path.insert(0, _lib)
    base = os.environ.get("SONDA_TMPDIR") or os.path.dirname(os.path.abspath(img))
    tmp = tempfile.mkdtemp(prefix=".gd_ext_", dir=base)
    try:
        if zipfile.is_zipfile(img):
            with zipfile.ZipFile(img) as z:
                cands = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(".img")
                         and not i.filename.startswith("__MACOSX/") and not os.path.basename(i.filename).startswith("._")]
                if len(cands) != 1:
                    raise RuntimeError("iris_detect_failed")
                info = cands[0]
                if shutil.disk_usage(tmp).free < info.file_size + (64 << 20):
                    raise RuntimeError(f"insufficient_temp_space:{base}")
                out = os.path.join(tmp, os.path.basename(info.filename))
                pending = 0
                with z.open(info) as fin, open(out, "wb") as dst:
                    while True:
                        chunk = fin.read(4 << 20)
                        if not chunk:
                            break
                        dst.write(chunk)
                        pending += len(chunk)
                        if pending >= (64 << 20):   # acota las paginas sucias (escritorio fluido)
                            dst.flush(); os.fsync(dst.fileno()); pending = 0
                    dst.flush(); os.fsync(dst.fileno())
        else:
            if shutil.disk_usage(tmp).free < 2 * os.path.getsize(img):
                raise RuntimeError(f"insufficient_temp_space:{base}")
            from dtr import extract_compressed_image
            out = extract_compressed_image(img, tmp, "json")
        if not os.path.isfile(out):
            raise RuntimeError("image_not_found")
        return out, tmp
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise

def remove_extracted(tmp: str) -> None:
    """Delete the temporary created by extract_hybrid_archive (only if it carries its prefix)."""
    if tmp and os.path.basename(os.path.normpath(tmp)).startswith(".gd_ext_") and os.path.isdir(tmp):
        shutil.rmtree(tmp, ignore_errors=True)

def resolve_custom_iris_plan(parent, det: dict, tr_fn):
    arch = det.get("architecture", "UNKNOWN_OR_NON_APA")
    prof = det.get("profile", "unknown")
    has_data = bool(det.get("part3_has_folders", False))   # the signal is a folder; a loose file is not enough
    if arch == "PURE_APA_NATIVE":
        return {"action": "flash", "flag": "--flash", "label": tr_fn("GUI_IRIS_PURE_APA", "Pure APA detected"), "status": tr_fn("GUI_IRIS_MSG_PURE", "🔭 Pure APA detected — flashing...")}
    if has_data:
        return {"action": "flash", "flag": "--flash-custom", "label": tr_fn("GUI_IRIS_HYBRID_DATA", "Hybrid + exFAT (with files)"), "status": tr_fn("GUI_IRIS_MSG_DATA", "🔭 Flashing hybrid system + exFAT with existing files...")}

    def _pick_tpl():
        tpl = pick_file(tr_fn("GUI_PICK_TPL", "Select JSON / BIN template"), ("*.json", "*.bin"), "Templates (JSON / BIN)")
        if not tpl:
            return {"action": "cancel"}
        try:
            if tpl.lower().endswith(".bin"):
                with open(tpl, "rb") as fb:
                    vbr = fb.read(512)
                if len(vbr) < 512 or vbr[3:11] != b"EXFAT   ":
                    raise ValueError("Invalid exFAT VBR header in .bin file")
            else:
                raw_j = json.loads(Path(tpl).read_text(encoding="utf-8"))
                if not isinstance(raw_j, dict):
                    raise ValueError("Invalid JSON object")
        except Exception as ex:
            messagebox.showerror(_t("GUI_TPL_BAD_T", "Invalid template"), _t("GUI_TPL_BAD_M", "Could not read the template (.json / .bin):\n{err}", err=ex), parent=parent)
            return {"action": "cancel"}
        return {"action": "tpl", "tpl_json": tpl, "label": Path(tpl).name}

    if prof not in ("nexus", "definitive"):
        return _pick_tpl()

    choice = ["cancel"]
    dlg = tk.Toplevel(parent)
    dlg.title("Nexus Sonda — Iris")
    dlg.resizable(False, False)
    dlg.transient(parent)
    from config import THEMES, load_cfg
    th = THEMES.get(load_cfg().get("THEME", "dark"), THEMES["dark"])
    dlg.configure(bg=th["bg"], padx=20, pady=16)
    msg = tr_fn("GUI_IRIS_ASK_HYBRID", "🔭 Iris detected profile {prof}\n\nDo you want to apply the {prof} folder layout or load a custom template (.json / .bin)?").replace("\\n", "\n").format(prof=prof)
    tk.Label(dlg, text=msg, bg=th["bg"], fg=th["fg"], font=("Sans", 10, "bold"), justify="left", wraplength=460).pack(anchor="w", pady=(0, 14))
    bf = tk.Frame(dlg, bg=th["bg"]); bf.pack(fill="x")
    def _pick(val):
        choice[0] = val; dlg.destroy()
    tk.Button(bf, text=tr_fn("GUI_IRIS_BTN_USE_PROF", "Use {prof}").format(prof=prof), bg="#2563eb", fg="#ffffff", font=("Sans", 9, "bold"), padx=12, pady=5, cursor="hand2", command=lambda: _pick("profile")).pack(side="left", padx=(0, 8))
    tk.Button(bf, text=tr_fn("GUI_IRIS_BTN_JSON_BIN", "Load JSON / BIN"), bg="#059669", fg="#ffffff", font=("Sans", 9, "bold"), padx=12, pady=5, cursor="hand2", command=lambda: _pick("tpl")).pack(side="left", padx=(0, 8))
    tk.Button(bf, text=tr_fn("GUI_CANCEL", "Cancel"), bg="#334155", fg="#ffffff", font=("Sans", 9), padx=10, pady=5, cursor="hand2", command=lambda: _pick("cancel")).pack(side="right")
    dlg.bind("<Escape>", lambda e: _pick("cancel"))
    dlg.update_idletasks()
    px = parent.winfo_rootx() + max(0, (parent.winfo_width() - dlg.winfo_reqwidth()) // 2)
    py = parent.winfo_rooty() + max(0, (parent.winfo_height() - dlg.winfo_height()) // 2)
    dlg.geometry(f"+{px}+{py}")
    dlg.grab_set()
    parent.wait_window(dlg)
    if choice[0] == "profile":
        return {"action": "flash", "flag": f"--flash-{prof}", "label": prof, "status": ""}
    if choice[0] == "tpl":
        return _pick_tpl()
    return {"action": "cancel"}



def scan_physical_drives_labels() -> list[str]:
    def _fmt_sz(b):
        for u in ("B", "K", "M", "G", "T"):
            if b < 1024:
                return f"{b:.1f}{u}" if u != "B" else f"{int(b)}B"
            b /= 1024.0
        return f"{b:.1f}P"
    _lib = str(Path(__file__).resolve().parent.parent / "lib")
    if _lib not in sys.path:
        sys.path.insert(0, _lib)
    from ssr import list_physical_disks as _list_disks
    items = []
    for d in _list_disks(include_system=True):
        tag = _cfg.TAG_PROTECTED if d.get("is_system") else _cfg.TAG_FREE
        if IS_WINDOWS:
            mps = ", ".join(d.get("mountpoints") or [])
            let_str = f"({mps}) " if mps else _t("GUI_NO_LETTER", "(No letter)") + " "
            items.append(f"{d['path']}  {let_str}({_fmt_sz(d['size_bytes'])})  {str(d.get('model') or 'Disk')[:22]}  {tag}")
        else:
            items.append(f"{d['path']}  ({_fmt_sz(d['size_bytes'])})  {str(d.get('model') or 'Disk')[:24]}  {tag}")
    return items

def iris_detect_target(app, target: str, tr_fn):
    root_dir = Path(__file__).resolve().parent.parent
    iris_bin = root_dir / "lib" / "iris.py"
    cmd = ([sys.executable, "--internal-run", "iris", "--detect", "--json", target] if getattr(sys, "frozen", False) else [sys.executable, str(iris_bin), "--detect", "--json", target])
    if not IS_WINDOWS and str(target).startswith("/dev/"):
        pw = prompt_sudo_password(app, tr_fn("GUI_SUDO_PROMPT", "Administrator privileges (sudo) are required to inspect {dev}. Enter your user password:").format(dev=target))
        if pw is None:
            return -1, {}
        res = subprocess.run(["sudo", "-S", "-p", ""] + cmd, input=pw + "\n", capture_output=True, text=True)
    else:
        res = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return res.returncode, json.loads(res.stdout or "{}")
    except Exception:
        return res.returncode, {}

def sync_nexus_editions_bg(tab):
    import config
    root_dir = Path(__file__).resolve().parent.parent
    fetch_bin = root_dir / "lib" / "fetch_release.py"
    try:
        pf = root_dir / "share/profiles/nexus.json"
        data = json.loads(pf.read_text(encoding="utf-8"))
        repo = data.get("repo", "Project-KOVA/psbbn-Nexus")
        res = subprocess.run(([sys.executable, "--internal-run", "fetch_release", "--list-assets", repo] if getattr(sys, "frozen", False) else [sys.executable, str(fetch_bin), "--list-assets", repo]), capture_output=True, text=True, timeout=10)
        assets = json.loads(res.stdout).get("assets", [])
        if not assets:
            return
        new_eds = []
        for a in assets:
            lbl = a.rsplit(".", 1)[0].replace("PSBBN-Nexus-", "").replace("PSBBN-", "")
            lbl = lbl.rsplit("-v", 1)[0].replace("-", " ").strip() or a
            new_eds.append({"id": a, "label": lbl})
        try:
            (config.get_paths()["cfg"] / "nexus_editions.json").write_text(json.dumps(new_eds, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
        def _ui():
            tab.ed_map = {e["label"]: e["id"] for e in new_eds}
            m = tab.ed_menu["menu"]; m.delete(0, "end")
            for e in new_eds:
                m.add_command(label=e["label"], command=lambda l=e["label"]: (tab.nexus_ed_var.set(tab.ed_map[l]), tab.ed_lbl_var.set(l), tab.select_card("universal")))
            tab.ed_lbl_var.set(new_eds[0]["label"]); tab.nexus_ed_var.set(new_eds[0]["id"])
            tab.log(f"[GITHUB] Ediciones sincronizadas: {[e['label'] for e in new_eds]}")
        tab.after(0, _ui)
    except Exception as ex:
        tab.after(0, lambda m=str(ex): tab.log(f"[GITHUB] Sync omitido: {m}"))

def prep_dl_nexus_worker(tab, sel_drv: str, dev: str, mode_flag: str = "--flash-nexus"):
    import threading, config
    root_dir = Path(__file__).resolve().parent.parent
    fetch_bin = root_dir / "lib" / "fetch_release.py"
    repo = json.loads((root_dir / "share/profiles/nexus.json").read_text()).get("repo", "Project-KOVA/psbbn-Nexus")
    cache_dir = config.get_paths()["img"]; cache_dir.mkdir(parents=True, exist_ok=True)
    kw = tab.nexus_ed_var.get() or "Official-Sony"
    try:
        tag = subprocess.run(([sys.executable, "--internal-run", "fetch_release", "--check-tag", repo] if getattr(sys, "frozen", False) else [sys.executable, str(fetch_bin), "--check-tag", repo]), capture_output=True, text=True, timeout=8).stdout.strip()
    except Exception:
        tag = ""
    idx_f = cache_dir / "cache_index.json"
    try: idx_data = json.loads(idx_f.read_text(encoding="utf-8")) if idx_f.exists() else {}
    except Exception: idx_data = {}
    c_key = f"{repo}::{kw}"
    entry = idx_data.get(c_key, {})
    file_tags = {v.get("file"): v.get("tag", "") for v in idx_data.values() if isinstance(v, dict) and v.get("file")}
    cached_imgs = [
        x for x in sorted(cache_dir.iterdir(), key=lambda f: f.stat().st_mtime, reverse=True)
        if x.is_file() and x.stat().st_size > 10485760 and x.name.lower().endswith((".img", ".zip", ".img.xz", ".xz"))
    ]
    reuse_path = None
    if len(cached_imgs) == 1 and entry.get("file") == cached_imgs[0].name:
        c_path = cached_imgs[0]
        c_tag = entry.get("tag", "")
        is_latest = bool(tag and c_tag == tag)
        unk = tab.tr("GUI_CACHE_UNKNOWN", "unknown")
        v_txt = tab.tr("GUI_CACHE_LATEST", "latest version ({tag})").format(tag=tag) if is_latest else tab.tr("GUI_CACHE_LOCAL", "local cached image (online: {tag})").format(tag=tag or unk)
        answer = ask_in_main(tab, lambda: messagebox.askyesnocancel(tab.tr("GUI_CACHE_T", "PSBBN Nexus cache"), tab.tr("GUI_CACHE_ASK_ONE", "You already have {what}:\n{name}\n\n• Yes: Reuse the cached image\n• No: Download again from GitHub\n• Cancel: Abort").format(what=v_txt, name=c_path.name), parent=tab.app))
        if answer is None:        # Cancel, or the dialog could not be shown
            tab.after(0, lambda: (tab._set_busy(False), tab.status_lbl.config(text=tab.tr("GUI_READY", "Ready.")))); return
        if answer:
            reuse_path = str(c_path)
    elif cached_imgs:
        pick_res = ["cancel"]
        def _ask_cache_combo():
            from tkinter import ttk
            th = config.THEMES.get(tab.cfg.get("THEME", "dark"), config.THEMES["dark"])
            dlg = tk.Toplevel(tab.app)
            dlg.title(tab.tr("GUI_CACHE_T", "PSBBN Nexus cache"))
            dlg.resizable(False, False)
            dlg.transient(tab.app)
            dlg.configure(bg=th["bg"], padx=20, pady=16)
            hdr = tab.tr("GUI_CACHE_ASK_MANY", "Found {n} cached images (online: {tag}).\nChoose which one to use or download a new one:").format(n=len(cached_imgs), tag=tag or tab.tr("GUI_CACHE_UNKNOWN", "unknown"))
            tk.Label(dlg, text=hdr, bg=th["bg"], fg=th["fg"], font=("Sans", 10, "bold"), justify="left", wraplength=500).pack(anchor="w", pady=(0, 10))
            opts = [
                f"{p.name}  ({p.stat().st_size / (1024**3):.2f} GB)" + (f"  [{file_tags[p.name]}]" if file_tags.get(p.name) else "")
                for p in cached_imgs
            ]
            def_idx = next((i for i, p in enumerate(cached_imgs) if p.name == entry.get("file")), 0)
            sel_v = tk.StringVar(value=opts[def_idx])
            dlg._sel_v = sel_v   # live reference: if Python frees the StringVar, the combobox goes blank
            cb = ttk.Combobox(dlg, textvariable=sel_v, values=opts, state="readonly", width=62, font=("Sans", 9))
            cb.current(def_idx)
            cb.pack(fill="x", pady=(0, 14))
            bf = tk.Frame(dlg, bg=th["bg"]); bf.pack(fill="x")
            def _done(val):
                pick_res[0] = val; dlg.destroy()
            tk.Button(bf, text=tab.tr("GUI_CACHE_USE", "✔ Use selected"), bg="#2563eb", fg="#ffffff", font=("Sans", 9, "bold"), padx=12, pady=5, cursor="hand2", command=lambda: _done(str(cached_imgs[max(0, cb.current())]))).pack(side="left", padx=(0, 8))
            tk.Button(bf, text=tab.tr("GUI_CACHE_NEW", "⬇ Download new"), bg="#059669", fg="#ffffff", font=("Sans", 9, "bold"), padx=12, pady=5, cursor="hand2", command=lambda: _done("download")).pack(side="left", padx=(0, 8))
            tk.Button(bf, text=tab.tr("GUI_CANCEL", "Cancel"), bg="#334155", fg="#ffffff", font=("Sans", 9), padx=10, pady=5, cursor="hand2", command=lambda: _done("cancel")).pack(side="right")
            dlg.bind("<Escape>", lambda e: _done("cancel"))
            dlg.protocol("WM_DELETE_WINDOW", lambda: _done("cancel"))      # the "X" of the window used to leave the worker waiting forever
            dlg.update_idletasks()
            px = tab.app.winfo_rootx() + max(0, (tab.app.winfo_width() - dlg.winfo_reqwidth()) // 2)
            py = tab.app.winfo_rooty() + max(0, (tab.app.winfo_height() - dlg.winfo_reqheight()) // 2)
            dlg.geometry(f"+{px}+{py}")
            dlg.grab_set()
            dlg.wait_window()          # modal: returns when the dialog is destroyed (any way), pick_res holds the choice
            return pick_res[0]
        choice = ask_in_main(tab, _ask_cache_combo, default="cancel")
        if choice == "cancel":
            tab.after(0, lambda: (tab._set_busy(False), tab.status_lbl.config(text=tab.tr("GUI_READY", "Ready.")))); return
        if choice != "download":
            reuse_path = choice
            p_sel = Path(reuse_path)
            idx_data[c_key] = {"repo": repo, "edition": kw, "tag": file_tags.get(p_sel.name) or tag, "file": p_sel.name}
            try: idx_f.write_text(json.dumps(idx_data, indent=2) + "\n", encoding="utf-8")
            except Exception: pass
    def _confirm_step():
        tab._set_busy(False)
        tab.status_lbl.config(text=tab.tr("GUI_READY", "Ready."))
        is_upd = (mode_flag == "--update")
        if reuse_path:
            if is_upd:
                tab._confirm_and_start_update(sel_drv, dev, reuse_path)
                return
            if not check_disk_fit(reuse_path, dev): return
            tab.ask_inline(sel_drv, tab.tr("GUI_FLASH_DESC_CACHE", "Format and flash (cache): {name}").format(name=Path(reuse_path).name), lambda: (tab._set_busy(True), tab.prog_var.set(0), tab.status_lbl.config(text=tab.tr("GUI_VALIDATING_TARGET", "⏳ Validating image and target drive...")), threading.Thread(target=tab._run_flash_worker, args=(reuse_path, dev, mode_flag), daemon=True).start()))
        else:
            if is_upd:
                rc_d, det_dev = iris_detect_target(tab.app, dev, tab.tr)
                if rc_d < 0: return
                if rc_d != 0 or det_dev.get("architecture") != "HYBRID_APA_EXFAT":
                    messagebox.showerror(tab.tr("GUI_UPD_NOUPD_T", "Update without formatting"), tab.tr("GUI_UPD_DEV_BAD", "The target drive does not contain a compatible Hybrid APA + exFAT system (or it is Pure APA). Use a clean install."), parent=tab.app)
                    return
                p_dev = det_dev.get("profile", "unknown")
                if p_dev in ("nexus", "definitive") and p_dev != "nexus":
                    messagebox.showerror(tab.tr("GUI_PROF_MISMATCH_T", "Incompatible profile"), tab.tr("GUI_PROF_MISMATCH_NEXUS", "The target drive is [{dev}], which is not compatible with PSBBN Nexus.").format(dev=p_dev), parent=tab.app)
                    return
                if not messagebox.askokcancel(tab.tr("GUI_UPD_EXP_T", "Nexus Sonda — Update [EXPERIMENTAL]"), tab.tr("GUI_UPD_EXP_DL", "⚠️ [EXPERIMENTAL] Update without formatting\n\n🔭 Iris detected drive: {dev} (Hybrid APA + exFAT)\n• Download: PSBBN Nexus ({kw})\n\nOnly the system will be updated; your games partition is not touched.\nClick OK if this is correct or Cancel to abort.").format(dev=p_dev, kw=kw), icon="warning", parent=tab.app):
                    return
            desc_txt = tab.tr("GUI_UPD_DESC_DL", "Download ({kw}) and update WITHOUT formatting").format(kw=kw) if is_upd else tab.tr("GUI_FLASH_DESC_DL", "Download ({kw}) and format the whole drive").format(kw=kw)
            tab.ask_inline(sel_drv, desc_txt, lambda: (tab._set_busy(True), tab.prog_var.set(0), tab.status_lbl.config(text=tab.tr("GUI_DOWNLOADING_NEXUS", "Downloading PSBBN Nexus...")), threading.Thread(target=lambda: run_safely(tab, run_dl_nexus_worker, tab, dev, tag, mode_flag, log=tab.log, on_error=tab._worker_failed), daemon=True).start()))
    tab.after(0, _confirm_step)

def run_dl_nexus_worker(tab, dev: str, tag: str = "", mode_flag: str = "--flash-nexus"):
    import config
    root_dir = Path(__file__).resolve().parent.parent
    fetch_bin = root_dir / "lib" / "fetch_release.py"
    repo = json.loads((root_dir / "share/profiles/nexus.json").read_text()).get("repo", "Project-KOVA/psbbn-Nexus")
    cache_dir = config.get_paths()["img"]; cache_dir.mkdir(parents=True, exist_ok=True)
    kw = tab.nexus_ed_var.get() or "Official-Sony"
    idx_f = cache_dir / "cache_index.json"
    try: idx_data = json.loads(idx_f.read_text(encoding="utf-8")) if idx_f.exists() else {}
    except Exception: idx_data = {}
    c_key = f"{repo}::{kw}"
    proc = subprocess.Popen(([sys.executable, "--internal-run", "fetch_release", repo, ".img.xz,.zip,.img", str(cache_dir), kw] if getattr(sys, "frozen", False) else [sys.executable, str(fetch_bin), repo, ".img.xz,.zip,.img", str(cache_dir), kw]), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    sha_state = "NONE"; dl_err = ""
    for line in iter(proc.stderr.readline, ""):
        st = line.strip()
        if st == "STEP:VERIFY_DL":
            tab.after(0, lambda: tab.status_lbl.config(text=tab.tr("GUI_VERIFY_DL", "⏳ Verifying download SHA-256 hash, please wait...")))
        elif st == "STEP:EXTRACT_DL":
            tab.after(0, lambda: tab.status_lbl.config(text=tab.tr("GUI_EXTRACT_DL", "📦 Decompressing image archive, please wait...")))
        elif st == "SHA256:OK": sha_state = "OK"
        elif st.startswith("FETCH_ERR:"): dl_err = st.split(":", 1)[1]
        elif st.startswith("PROGRESS:"):
            v = float(st.split(":", 1)[1].split("%")[0])
            tab.after(0, lambda val=v: (tab.prog_var.set(val), tab.status_lbl.config(text=tab.tr("GUI_DOWNLOADING_PCT", "Downloading image: {pct}%").format(pct=int(val)))))
    img = proc.stdout.read().strip(); rc_dl = proc.wait()
    if rc_dl != 0 or not img:
        if "SHA256" in dl_err:
            m_dl = tab.tr("GUI_ERR_DL_SHA", "Downloaded file failed SHA-256 integrity check and was removed.")
        elif "not found" in dl_err:
            m_dl = tab.tr("GUI_ERR_DL_404", "Requested release asset was not found on GitHub.")
        else:
            m_dl = tab.tr("GUI_ERR_DL_NET", "Download failed or was interrupted (network error or GitHub unreachable).")
            if dl_err:
                m_dl += f"\n\n[{dl_err}]"
        if dl_err:
            tab.after(0, lambda d=dl_err: tab.log(f"[FETCH-ERR] {d}"))
        tab.after(0, lambda m=m_dl: (tab._set_busy(False), tab.select_card(tab.selected_card), tab.status_lbl.config(text=m), messagebox.showerror("Nexus Sonda — Error", m, parent=tab.app))); return
    idx_data[c_key] = {"repo": repo, "edition": kw, "tag": tag, "file": Path(img).name}
    try: idx_f.write_text(json.dumps(idx_data, indent=2) + "\n", encoding="utf-8")
    except Exception: pass
    tab._pending_nexus_dl = img
    dl_msg = (tab.tr("GUI_DL_SHA_OK", "✔ Download SHA-256 OK — Writing image to disk..."), "#10b981") if sha_state == "OK" else (tab.tr("GUI_DL_NOSHA", "ℹ Download OK (no SHA256SUMS at source) — Writing image..."), "#38bdf8")
    tab.after(0, lambda m=dl_msg: (tab.hash_lbl.config(text=m[0], fg=m[1]), tab.prog_var.set(0), tab.status_lbl.config(text=tab.tr("GUI_VALIDATING_TARGET", "⏳ Validating image and target drive..."))))
    tab._run_flash_worker(img, dev, mode_flag)

def prompt_keep_downloaded_image(tab, dl_path: str):
    from tkinter import filedialog
    import config
    p_dl = Path(dl_path)
    if not p_dl.is_file():
        return
    choice = ["keep"]
    dlg = tk.Toplevel(tab.app)
    dlg.title("Nexus Sonda — PSBBN Nexus")
    dlg.resizable(False, False)
    dlg.transient(tab.app)
    th = config.THEMES.get(tab.cfg.get("THEME", "dark"), config.THEMES["dark"])
    dlg.configure(bg=th["bg"], padx=20, pady=16)
    msg = tab.tr("GUI_KEEP_DL_MSG", "Flashing completed successfully.\n\nDo you want to keep the downloaded image ({name}) on your drive to avoid downloading it again in the future?").replace("\\n", "\n").format(name=p_dl.name)
    tk.Label(dlg, text=msg, bg=th["bg"], fg=th["fg"], font=("Sans", 10, "bold"), justify="left", wraplength=480).pack(anchor="w", pady=(0, 8))
    tk.Label(dlg, text=str(p_dl.parent), bg=th["bg"], fg=th["muted"], font=("Monospace", 8), justify="left", wraplength=480).pack(anchor="w", pady=(0, 14))
    bf = tk.Frame(dlg, bg=th["bg"]); bf.pack(fill="x")
    def _sel(v):
        choice[0] = v; dlg.destroy()
    tk.Button(bf, text=tab.tr("GUI_KEEP_DL_DEF", "Keep in default folder"), bg="#2563eb", fg="#ffffff", font=("Sans", 9, "bold"), padx=11, pady=5, cursor="hand2", command=lambda: _sel("keep")).pack(side="left", padx=(0, 6))
    tk.Button(bf, text=tab.tr("GUI_KEEP_DL_MOVE", "Save to another folder..."), bg="#059669", fg="#ffffff", font=("Sans", 9, "bold"), padx=11, pady=5, cursor="hand2", command=lambda: _sel("move")).pack(side="left", padx=(0, 6))
    tk.Button(bf, text=tab.tr("GUI_KEEP_DL_DEL", "Delete file"), bg="#dc2626", fg="#ffffff", font=("Sans", 9, "bold"), padx=11, pady=5, cursor="hand2", command=lambda: _sel("delete")).pack(side="right")
    dlg.bind("<Escape>", lambda e: _sel("keep"))
    dlg.update_idletasks()
    px = tab.app.winfo_rootx() + max(0, (tab.app.winfo_width() - dlg.winfo_reqwidth()) // 2)
    py = tab.app.winfo_rooty() + max(0, (tab.app.winfo_height() - dlg.winfo_reqheight()) // 2)
    dlg.geometry(f"+{px}+{py}")
    dlg.grab_set()
    tab.app.wait_window(dlg)
    idx_f = config.get_paths()["img"] / "cache_index.json"
    if choice[0] == "move":
        dst_dir = filedialog.askdirectory(title=tab.tr("GUI_KEEP_DL_PICK", "Select destination folder"), parent=tab.app)
        if dst_dir:
            try:
                dst_file = Path(dst_dir) / p_dl.name
                shutil.move(str(p_dl), str(dst_file))
                if idx_f.is_file():
                    d = json.loads(idx_f.read_text(encoding="utf-8"))
                    d = {k: v for k, v in d.items() if v.get("file") != p_dl.name}
                    idx_f.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
                messagebox.showinfo("Nexus Sonda", f"{dst_file}", parent=tab.app)
            except Exception as ex:
                messagebox.showerror("Nexus Sonda", str(ex), parent=tab.app)
    elif choice[0] == "delete":
        try:
            p_dl.unlink(missing_ok=True)
            if idx_f.is_file():
                d = json.loads(idx_f.read_text(encoding="utf-8"))
                d = {k: v for k, v in d.items() if v.get("file") != p_dl.name}
                idx_f.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass


def ask_inline_confirm(app, tr_fn, dev_info: str, desc: str, cb):
    if IS_WINDOWS:
        ok_win = messagebox.askokcancel(
            "Nexus Sonda — " + tr_fn("GUI_WIN_EXP_T", "IMPORTANT!"),
            tr_fn(
                "GUI_WIN_EXP_M",
                "⚠️ IMPORTANT!! This method is experimental on Windows.\n\nIgnore the Windows unmount/disconnect notification for your USB/microSD adapter. DO NOT unplug it or you may irreversibly damage your drive.\n\nClick OK to continue or Cancel to abort."
            ).replace("\\n", "\n"),
            icon="warning",
            parent=app,
        )
        if not ok_win:
            return
    dlg = tk.Toplevel(app)
    dlg.title(tr_fn("GUI_CONFIRM_T", "Nexus Sonda — Confirmation"))
    dlg.resizable(False, False)
    dlg.transient(app)
    dlg.configure(bg="#450a0a", padx=18, pady=14, highlightbackground="#ef4444", highlightthickness=2)
    warn_txt = tr_fn("GUI_CONFIRM_WARN", "⚠️  DISCLAIMER: All data on the affected partitions of {dev} will be irreversibly lost.\n\nOperation: {desc}").format(dev=dev_info, desc=desc)
    if IS_WINDOWS:
        warn_txt = tr_fn("GUI_CONFIRM_WIN", "[EXPERIMENTAL - Windows]\n\n{warn}\n\nℹ️ NOTE: Windows may play a sound or show a disconnected-drive notice while the card is prepared; this is normal, do not unplug the adapter.").format(warn=warn_txt)
    tk.Label(dlg, text=warn_txt, fg="#ffffff", bg="#450a0a", font=("Sans", 10, "bold"), anchor="w", justify="left", wraplength=460).pack(fill="x", pady=(0, 12))
    cr = tk.Frame(dlg, bg="#450a0a"); cr.pack(fill="x")
    tk.Label(cr, text=tr_fn("GUI_TYPE_YES", "👉 Type YES in capitals:"), fg="#fde047", bg="#450a0a", font=("Sans", 10, "bold")).pack(side="left", padx=(0, 8))
    ent = tk.Entry(cr, font=("Monospace", 11, "bold"), width=8, justify="center", bg="#ffffff", fg="#0f172a", insertbackground="#0f172a", relief="solid", bd=2)
    ent.pack(side="left", padx=(0, 10))
    def _go(event=None):
        if ent.get().strip() == "YES":
            dlg.destroy()
            cb()
    btn_ok = tk.Button(cr, text=tr_fn("GUI_CONFIRM_BTN", "Confirm"), state="disabled", bg="#dc2626", fg="#ffffff", font=("Sans", 9, "bold"), padx=10, pady=3, command=_go)
    btn_ok.pack(side="left", padx=(0, 6))
    tk.Button(cr, text=tr_fn("GUI_CANCEL", "Cancel"), bg="#334155", fg="#ffffff", font=("Sans", 9), padx=8, pady=3, command=dlg.destroy).pack(side="left")
    ent.bind("<KeyRelease>", lambda e: btn_ok.config(state="normal" if ent.get().strip() == "YES" else "disabled"))
    ent.bind("<Return>", _go)
    dlg.bind("<Escape>", lambda e: dlg.destroy())
    dlg.update_idletasks()
    px = app.winfo_rootx() + max(0, (app.winfo_width() - dlg.winfo_width()) // 2)
    py = app.winfo_rooty() + max(0, (app.winfo_height() - dlg.winfo_height()) // 2)
    dlg.geometry(f"+{px}+{py}")
    dlg.grab_set()
    ent.focus_force()
