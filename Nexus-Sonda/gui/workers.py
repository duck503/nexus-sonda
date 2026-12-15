#!/usr/bin/env python3
import json
import shutil
import subprocess
from pathlib import Path
from tkinter import messagebox
from config import OSDETECT_BIN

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

def open_terminal(cmd_list, env=None, dev_mode=False, log_fn=None):
    found = find_terminal()
    if not found:
        msg = "No se detectó ningún emulador de terminal compatible (gnome-terminal, konsole, xfce4-terminal, xterm...)."
        if dev_mode and log_fn:
            log_fn(f"[TERM-WARN] {msg}")
        messagebox.showerror("Terminal no encontrada", msg + "\n\nInstala uno (ej. sudo apt install xterm) e inténtalo de nuevo.")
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
        tag = "[LIBRE]" if chk.returncode == 0 else "[SO PROTEGIDO]"
        items.append(f"{path}  ({size_str})  {(d.get('model') or 'Disk').strip()[:24]}  {tag}")
    return items

def check_disk_fit(img: str, dev: str) -> bool:
    import zipfile
    p_img = Path(img)
    img_sz = p_img.stat().st_size
    if zipfile.is_zipfile(p_img):
        try:
            with zipfile.ZipFile(p_img) as zf:
                img_sz = next((zi.file_size for zi in zf.infolist() if zi.filename.lower().endswith(".img") and not zi.is_dir()), img_sz)
        except Exception:
            pass
    dev_sz = int(subprocess.check_output(["lsblk", "-b", "-dn", "-o", "SIZE", dev], text=True).strip() or 0)
    if dev_sz <= 0:
        messagebox.showerror("Sin medio detectado", f"La unidad {dev} no tiene ningún disco o tarjeta insertada (0 bytes). Pulsa Refresh.")
        return False
    if img_sz > dev_sz:
        messagebox.showerror("Disco insuficiente", f"La imagen ({img_sz / (1024**3):.2f} GB) es mayor que el disco destino ({dev_sz / (1024**3):.2f} GB).")
        return False
    return True


import os
import tkinter as tk

def prompt_sudo_password(parent, reason="Administrator authorization required"):
    if os.geteuid() == 0:
        return ""
    if subprocess.run(["sudo", "-n", "true"], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True).returncode == 0:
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
        chk = subprocess.run(["sudo", "-S", "-p", "", "-v"], input=pw + "\n", text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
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
    tk.Button(bf, text="Cancel", bg="#334155", fg="#ffffff", font=("Sans", 10), padx=14, pady=6, cursor="hand2", command=dlg.destroy).pack(side="right", padx=(0, 10))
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
    if os.geteuid() == 0:
        return subprocess.Popen(cmd_list, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if password:
        proc = subprocess.Popen(["sudo", "-S", "-p", ""] + cmd_list, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            proc.stdin.write(password + "\n")
            proc.stdin.flush()
            proc.stdin.close()
        except Exception:
            pass
        return proc
    return subprocess.Popen(["sudo", "-n"] + cmd_list, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

def pick_file(title="Select file", patterns=("*.img", "*.xz", "*.zip", "*.7z", "*.gz"), label="PSBBN Images"):
    from tkinter import filedialog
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


def resolve_custom_iris_plan(parent, det: dict, tr_fn):
    arch = det.get("architecture", "UNKNOWN_OR_NON_APA")
    prof = det.get("profile", "unknown")
    has_data = bool(det.get("part3_has_data", False))
    if arch == "PURE_APA_NATIVE":
        return {"action": "flash", "flag": "--flash", "label": tr_fn("GUI_IRIS_PURE_APA", "Pure APA detected"), "status": tr_fn("GUI_IRIS_MSG_PURE", "🔭 Pure APA detected — flashing...")}
    if has_data:
        return {"action": "flash", "flag": "--flash-custom", "label": tr_fn("GUI_IRIS_HYBRID_DATA", "Hybrid + exFAT (with files)"), "status": tr_fn("GUI_IRIS_MSG_DATA", "🔭 Flashing hybrid system + exFAT with existing files...")}
    known = prof if prof in ("nexus", "definitive") else "custom"
    choice = ["cancel"]
    dlg = tk.Toplevel(parent)
    dlg.title("Nexus Sonda — Iris")
    dlg.resizable(False, False)
    dlg.transient(parent)
    from config import THEMES, load_cfg
    th = THEMES.get(load_cfg().get("THEME", "dark"), THEMES["dark"])
    dlg.configure(bg=th["bg"], padx=20, pady=16)
    msg = tr_fn("GUI_IRIS_ASK_HYBRID", "🔭 Hybrid layout detected (profile: {prof}, empty Partition 3).\n\nApply this distribution's folder layout or load a custom JSON?").format(prof=known)
    tk.Label(dlg, text=msg, bg=th["bg"], fg=th["fg"], font=("Sans", 10, "bold"), justify="left", wraplength=460).pack(anchor="w", pady=(0, 14))
    bf = tk.Frame(dlg, bg=th["bg"]); bf.pack(fill="x")
    def _pick(val):
        choice[0] = val; dlg.destroy()
    tk.Button(bf, text=tr_fn("GUI_IRIS_BTN_USE_PROF", "Use {prof}").format(prof=known), bg="#2563eb", fg="#ffffff", font=("Sans", 9, "bold"), padx=12, pady=5, cursor="hand2", command=lambda: _pick("profile")).pack(side="left", padx=(0, 8))
    tk.Button(bf, text=tr_fn("GUI_IRIS_BTN_JSON", "Load custom JSON"), bg="#059669", fg="#ffffff", font=("Sans", 9, "bold"), padx=12, pady=5, cursor="hand2", command=lambda: _pick("json")).pack(side="left", padx=(0, 8))
    tk.Button(bf, text=tr_fn("GUI_CANCEL", "Cancel"), bg="#334155", fg="#ffffff", font=("Sans", 9), padx=10, pady=5, cursor="hand2", command=lambda: _pick("cancel")).pack(side="right")
    dlg.bind("<Escape>", lambda e: _pick("cancel"))
    dlg.update_idletasks()
    px = parent.winfo_rootx() + max(0, (parent.winfo_width() - dlg.winfo_reqwidth()) // 2)
    py = parent.winfo_rooty() + max(0, (parent.winfo_height() - dlg.winfo_reqheight()) // 2)
    dlg.geometry(f"+{px}+{py}")
    dlg.grab_set()
    parent.wait_window(dlg)
    if choice[0] == "profile":
        flag = f"--flash-{known}" if known in ("nexus", "definitive") else "--flash-custom"
        return {"action": "flash", "flag": flag, "label": known, "status": ""}
    if choice[0] == "json":
        tpl = pick_file("Seleccionar plantilla JSON", ("*.json",), "JSON Profiles")
        if not tpl:
            return {"action": "cancel"}
        try:
            raw_j = json.loads(Path(tpl).read_text(encoding="utf-8"))
            if not isinstance(raw_j, dict):
                raise ValueError("Invalid JSON object")
        except Exception as ex:
            messagebox.showerror("JSON inválido", f"No se pudo leer la plantilla JSON:\n{ex}")
            return {"action": "cancel"}
        return {"action": "tpl", "tpl_json": tpl, "label": Path(tpl).name}
    return {"action": "cancel"}


def run_raw_hybrid_preserve_worker(img: str, dev: str, pw: str, fast_verify: bool, prof: str, on_progress, on_status, on_hash, on_log, on_done):
    import shlex
    from config import ROOT_DIR
    dtr_bin = str(ROOT_DIR / "lib" / "dtr.py")
    iris_bin = str(ROOT_DIR / "lib" / "iris.py")
    v_mode = "fast" if fast_verify else "strict"
    p_arg = f" --profile {shlex.quote(prof)}" if prof in ("nexus", "definitive") else ""
    py_json = 'import json,sys; w=json.loads(sys.argv[1]); v=json.loads(sys.argv[2]); print(json.dumps({"schema_version":1,"status":"ok","action":"flash-preserve","image_sha256":w.get("image_sha256",""),"disk_sha256":v.get("disk_sha256","")}))'
    script = (
        f"set -e; TMP_IMG=''; cleanup(){{ [ -n \"$TMP_IMG\" ] && rm -f \"$TMP_IMG\"; }}; trap cleanup EXIT; "
        f"SRC={shlex.quote(img)}; "
        f"case \"$SRC\" in *.xz|*.zip|*.7z|*.gz) echo STEP:EXTRACT_IMG >&2; TMP_IMG=$(mktemp /var/tmp/sonda_raw.XXXXXX.img); "
        f"case \"$SRC\" in *.xz) xz -dc \"$SRC\" > \"$TMP_IMG\";; *.gz) gzip -dc \"$SRC\" > \"$TMP_IMG\";; *.zip) unzip -p \"$SRC\" '*.img' > \"$TMP_IMG\";; *.7z) 7z e -so \"$SRC\" '*.img' > \"$TMP_IMG\";; esac; SRC=\"$TMP_IMG\";; esac; "
        f"umount {shlex.quote(dev)}?* 2>/dev/null || true; "
        f"w=$(ionice -c 3 nice -n 19 python3 -u {shlex.quote(dtr_bin)} write --img \"$SRC\" --dev {shlex.quote(dev)}); "
        f"echo VERIFYING_HASH >&2; "
        f"v=$(ionice -c 3 nice -n 19 python3 -u {shlex.quote(dtr_bin)} verify --img \"$SRC\" --dev {shlex.quote(dev)} --mode {v_mode}); "
        f"python3 {shlex.quote(iris_bin)} --fix-checksum{p_arg} --plain {shlex.quote(dev)} >/dev/null 2>&1 || true; "
        f"python3 -c {shlex.quote(py_json)} \"$w\" \"$v\""
    )
    cmd = ["systemd-inhibit", "--what=idle:sleep:handle-lid-switch", "--who=Nexus Sonda", "--why=Flashing PSBBN drive", "bash", "-c", script]
    proc = popen_elevated(cmd, pw)
    for line in proc.stderr:
        s = line.strip()
        on_log(s)
        if s == "STEP:EXTRACT_IMG":
            on_status("📦 Descomprimiendo imagen, espere por favor...")
        elif s == "VERIFYING_HASH":
            on_hash()
        elif s.startswith("PROGRESS:"):
            parts = s.split(":", 1)[1].split("|")
            val = float(parts[0].replace("%", "").strip())
            mb = f" ({parts[1].strip()})" if len(parts) > 1 else ""
            on_progress(val, mb)
    out = proc.stdout.read().strip()
    rc = proc.wait()
    on_done(rc, out)
