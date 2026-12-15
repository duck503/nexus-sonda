#!/usr/bin/env bash
set -euo pipefail

MNT="${1:-}"
if [ -z "$MNT" ]; then
    DEV=$(blkid -L nexus 2>/dev/null || true)
    [ -z "$DEV" ] && { echo "[ERROR] 'nexus' drive not found."; exit 1; }
    MNT=$(findmnt -rn -S "$DEV" -o TARGET | head -n 1)
    if [ -z "$MNT" ]; then
        udisksctl mount -b "$DEV" >/dev/null 2>&1
        MNT=$(findmnt -rn -S "$DEV" -o TARGET | head -n 1)
    fi
fi

ART_DIR="$MNT/ART"
[ ! -d "$ART_DIR" ] && { echo "[ERROR] ART directory not found at $ART_DIR"; exit 1; }
mkdir -p "$ART_DIR/PSBBN" "$ART_DIR/SCROLL"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LANG_DIR="$(cd "${SCRIPT_DIR}/../share/lang" && pwd)"
MSG_ART_TITLE="PSBBN Nexus — Artwork"
MSG_ART_PROG="Downloading/converting missing covers (ART/PSBBN & ART/SCROLL)..."
MSG_ART_DONE="Artwork check finished."
MSG_ART_NONE="All PSBBN & SCROLL covers are already up to date."
MSG_ART_STATS="Downloaded: {dl}  |  Converted: {cv}"
MSG_ART_CLOSE="Close"

RAW_LOCALE="${LC_ALL:-${LC_MESSAGES:-$LANG}}"
SYS_CODE="${RAW_LOCALE%%_*}"; SYS_CODE="${SYS_CODE%%.*}"; SYS_CODE="${SYS_CODE,,}"
if [ -n "$SYS_CODE" ] && [ "$SYS_CODE" != "en" ] && [ -f "${LANG_DIR}/${SYS_CODE}.lang" ]; then
    while IFS='=' read -r key val; do
        [[ "$key" =~ ^MSG_ART_[A-Z0-9_]+$ ]] || continue
        val=$(printf '%s' "$val" | sed 's/^["'"'']//;s/["'"'']$//')
        printf -v "$key" '%s' "$val"
    done < "${LANG_DIR}/${SYS_CODE}.lang"
fi

printf -v RAW_HOST "https://raw.%s.com" "githubusercontent"
PSBBN_REPO="CosmicScale/psbbn-art-database/refs/heads/main/art"
OPL_REPO="Luden02/psx-ps2-opl-art-database/refs/heads/main"

python3 - "$ART_DIR" "${RAW_HOST}/${PSBBN_REPO}" "${RAW_HOST}/${OPL_REPO}" \
    "$MSG_ART_TITLE" "$MSG_ART_PROG" "$MSG_ART_DONE" "$MSG_ART_STATS" "$MSG_ART_CLOSE" "$MSG_ART_NONE" << 'PY'
import os, re, sys, threading, urllib.request
try:
    from PIL import Image
except ImportError:
    print("[ERROR] python3-pil is required (sudo apt install python3-pil)")
    sys.exit(2)

art_dir, psbbn_url, opl_url, win_title, prog_label, done_label, stats_tpl, close_label, none_label = sys.argv[1:10]
psbbn_dir = os.path.join(art_dir, "PSBBN")
scroll_dir = os.path.join(art_dir, "SCROLL")
id_re = re.compile(r'([A-Z]{4}_\d{3}\.\d{2})')

game_ids, cov_map, lgo_map = set(), {}, {}
for fname in sorted(os.listdir(art_dir)):
    fpath = os.path.join(art_dir, fname)
    if not os.path.isfile(fpath): continue
    m = id_re.search(fname.upper())
    if not m: continue
    gid = m.group(1)
    game_ids.add(gid)
    if "_COV." in fname.upper(): cov_map[gid] = fpath
    elif "_LGO." in fname.upper(): lgo_map[gid] = fpath

pending = [g for g in sorted(game_ids) if (not os.path.exists(os.path.join(psbbn_dir, f"{g}.png"))) or (not os.path.exists(os.path.join(scroll_dir, f"{g}_LGO.png")))]
if not pending:
    print(none_label)
    sys.exit(0)

def process_all(on_step=None, on_done=None):
    total = len(pending)
    dl_count, cv_count = 0, 0
    for idx, gid in enumerate(pending, 1):
        if on_step: on_step(idx, total, gid)
        out_p = os.path.join(psbbn_dir, f"{gid}.png")
        if not os.path.exists(out_p):
            downloaded = False
            try:
                req = urllib.request.Request(f"{psbbn_url}/{gid}.png", headers={"User-Agent": "Nexus-Sonda"})
                with urllib.request.urlopen(req, timeout=8) as resp, open(out_p, "wb") as f:
                    f.write(resp.read())
                with Image.open(out_p) as im:
                    im.convert("RGB").resize((256, 256), Image.Resampling.LANCZOS).save(out_p, "PNG")
                downloaded = True
                dl_count += 1
            except Exception:
                if os.path.exists(out_p): os.remove(out_p)
            if not downloaded and gid in cov_map:
                with Image.open(cov_map[gid]) as im:
                    im.convert("RGB").resize((256, 256), Image.Resampling.LANCZOS).save(out_p, "PNG")
                cv_count += 1

        out_l = os.path.join(scroll_dir, f"{gid}_LGO.png")
        if not os.path.exists(out_l):
            if gid in lgo_map:
                with Image.open(lgo_map[gid]) as im:
                    im.convert("RGBA").resize((300, 125), Image.Resampling.LANCZOS).save(out_l, "PNG")
                cv_count += 1
            else:
                for sub in ("PS2", "PS1"):
                    try:
                        req = urllib.request.Request(f"{opl_url}/{sub}/{gid}/{gid}_LGO.png", headers={"User-Agent": "Nexus-Sonda"})
                        with urllib.request.urlopen(req, timeout=8) as resp, open(out_l, "wb") as f:
                            f.write(resp.read())
                        with Image.open(out_l) as im:
                            im.convert("RGBA").resize((300, 125), Image.Resampling.LANCZOS).save(out_l, "PNG")
                        dl_count += 1
                        break
                    except Exception:
                        if os.path.exists(out_l): os.remove(out_l)
    if on_done: on_done(dl_count, cv_count)

try:
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk(); root.title(win_title); root.configure(bg="#0f172a"); root.resizable(False, False)
    s = ttk.Style(); s.theme_use("clam")
    s.configure("N.Horizontal.TProgressbar", troughcolor="#1e293b", background="#10b981", bordercolor="#0f172a", lightcolor="#10b981", darkcolor="#059669")
    frm = tk.Frame(root, bg="#0f172a", padx=28, pady=22); frm.pack()
    title_lbl = tk.Label(frm, text=prog_label, fg="#f8fafc", bg="#0f172a", font=("Sans", 10, "bold"))
    title_lbl.pack(pady=(0, 10))
    bar = ttk.Progressbar(frm, style="N.Horizontal.TProgressbar", orient="horizontal", length=360, mode="determinate", maximum=len(pending))
    bar.pack(pady=(0, 8))
    status = tk.Label(frm, text="", fg="#94a3b8", bg="#0f172a", font=("Sans", 9)); status.pack()
    btn = tk.Button(frm, text=close_label, command=root.destroy, bg="#10b981", fg="#ffffff", activebackground="#059669", activeforeground="#ffffff", relief="flat", padx=22, pady=6, font=("Sans", 9, "bold"), cursor="hand2")
    def step(i, t, g): root.after(0, lambda: (bar.configure(value=i), status.configure(text=f"{g}  ({i}/{t})")))
    def done(dl, cv):
        def _ui():
            try: msg = stats_tpl.format(dl=dl, cv=cv)
            except Exception: msg = f"Downloaded: {dl}  |  Converted: {cv}"
            title_lbl.configure(text=done_label, fg="#10b981"); status.configure(text=msg, fg="#f8fafc")
            btn.pack(pady=(14, 0)); btn.focus_set(); root.bind("<Return>", lambda e: root.destroy())
        root.after(100, _ui)
    threading.Thread(target=process_all, args=(step, done), daemon=True).start()
    root.eval('tk::PlaceWindow . center'); root.mainloop()
except Exception:
    process_all()
PY
sync -f "$MNT"
