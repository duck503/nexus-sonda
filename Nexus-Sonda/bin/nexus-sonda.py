#!/usr/bin/env python3
import json
import os
from pathlib import Path
import subprocess
import sys

if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    ROOT_DIR = Path(sys._MEIPASS).resolve()
    BIN_DIR = ROOT_DIR / "bin"
else:
    BIN_DIR = Path(__file__).resolve().parent
    ROOT_DIR = BIN_DIR.parent
LIB_DIR = ROOT_DIR / "lib"
GUI_APP = ROOT_DIR / "gui" / "launcher.py"
VERSION_FILE = ROOT_DIR / "VERSION"
IRIS_BIN = LIB_DIR / "iris.py"
GD_BIN = LIB_DIR / "goldendisk.py"
LORRI_BIN = LIB_DIR / "lorri.py"

if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

from ssr import IS_WINDOWS, list_physical_disks

def get_version() -> str:
    if VERSION_FILE.is_file():
        return VERSION_FILE.read_text(encoding="utf-8").strip()
    return "0.0.0"

def print_help() -> None:
    ver = get_version()
    print(
        f"""PSBBN Nexus Sonda v{ver} — Cross-Platform PS2 APA + exFAT Drive Tool

Usage:
  nexus-sonda [OPTIONS]

Options:
  --gui                     Launch graphical desktop interface (Tkinter)
  --list-disks              List eligible physical drives (excludes OS system drives)
  --detect <target>         Inspect image or physical drive layout and APA checksum
  --flash-clean             Clean full flash + expand Partition 3 + format exFAT (32K)
  --update-sys              Non-destructive system update (preserves Partition 3 data)
  --include-system           Include OS-protected disks when listing drives
  --human                    Human-readable output mode (default)
  --flash-nexus / --flash-custom / --update-nexus / --update-custom / --fix-nexus / --fix-definitive
  --launch-definitive       Clone/update and launch official PSBBN Definitive in terminal
  --fix-checksum            Recalculate and repair PS2 APA sector-0 checksum
  --img <file>              Source image (.img, .img.xz, .zip, .tar.gz, .7z)
  --dev <device>            Target whole disk (/dev/sdX, /dev/nvme0n1, \\\\.\\PhysicalDriveN)
  --profile <name>          Profile: auto | nexus | definitive | custom (default: auto)
  --tpl <file>              Custom exFAT template (.json or .bin)
  --verify <mode>           Post-write verification: strict | fast (default: strict)
  --dry-run                 Validate inputs and target geometry without writing
  --confirm                 Confirm destructive disk operation
  --json                    Emit structured JSON output (schema_version: 2)
  --plain                   Emit plain key=value output
  --version                 Show version information
  --lorri <target> [...]    Look at a hybrid Nexus disk; repairs a zeroed header only with --reference IMG and --confirm-name DEV (--backup-dir DIR sets where the saved copy goes)
  --diag DEVICE             Read-only diagnostic report (JSON, no serial numbers); --out FILE also saves it as UTF-8
  --bench-mib N             With --diag: size of the read benchmark in MiB (1-512)
  --help, -h                Show this help message
"""
    )

def _elevate_if_needed() -> None:
    if IS_WINDOWS:
        import ctypes
        try:
            is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            is_admin = False
        if not is_admin:
            print("[INFO] Requesting Windows Administrator privileges (UAC)...")
            params = subprocess.list2cmdline([str(Path(__file__).resolve()), *sys.argv[1:]])
            rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
            sys.exit(0 if rc > 32 else 1)
    else:
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            # Pass the tuning variables by name: sudo-rs does not support preserving the whole environment.
            keep = ",".join(("PYTHONUNBUFFERED", "SONDA_TMPDIR", "SONDA_FLUSH_MIB", "SONDA_FINAL_CHECK",
                             "SONDA_VERIFY_REOPEN", "SONDA_DEF_DIR"))
            os.execvp("sudo", ["sudo", f"--preserve-env={keep}", sys.executable,
                               str(Path(__file__).resolve()), *sys.argv[1:]])

def interactive_menu() -> None:
    ver = get_version()
    print(f"\n=== PSBBN Nexus Sonda v{ver} ({'Windows' if IS_WINDOWS else 'Linux'}) ===")
    print("1) Launch Graphical UI (Recommended)")
    print("2) List eligible physical drives")
    print("3) Inspect an image or drive (Iris)")
    print("4) Clean Flash drive (APA + exFAT 32K)")
    print("5) Non-destructive System Update (preserve Partition 3)")
    print("0) Exit")
    choice = input("\nSelect option [1]: ").strip() or "1"

    if choice == "1":
        if not GUI_APP.is_file():
            sys.exit("GUI module not found.")
        _elevate_if_needed()
        os.execv(sys.executable, [sys.executable, str(GUI_APP)])

    elif choice == "2":
        disks = list_physical_disks(include_system=False)
        if not disks:
            print("No eligible external/secondary drives detected.")
        for d in disks:
            print(f"  {d['path']}  |  {d['size_human']}  |  {d['model']} ({d['transport']})")

    elif choice == "3":
        tgt = input("Enter image path or drive path: ").strip().strip('"')
        if tgt:
            subprocess.run(_py_module_cmd(IRIS_BIN, ["--detect", tgt]))

    elif choice in ("4", "5"):
        _elevate_if_needed()
        disks = list_physical_disks(include_system=False)
        if not disks:
            sys.exit("No eligible target drives found.")
        print("\nAvailable target drives:")
        for idx, d in enumerate(disks, 1):
            print(f"  {idx}) {d['path']} — {d['size_human']} — {d['model']} ({d['transport']})")
        sel = input("Select drive number: ").strip()
        if not sel.isdigit() or not (1 <= int(sel) <= len(disks)):
            sys.exit("Invalid selection.")
        dev = disks[int(sel) - 1]["path"]
        img = input("Enter path to source image (.img / .img.xz / .zip): ").strip().strip('"')
        if not os.path.isfile(img):
            sys.exit(f"Image not found: {img}")
        act = "--flash-clean" if choice == "4" else "--update-sys"
        ans = input(f"Type YES to confirm {act} on {dev}: ").strip()
        if ans != "YES":
            sys.exit("Aborted by user.")
        sys.exit(_run_child(_py_module_cmd(GD_BIN, [act, "--img", img, "--dev", dev, "--confirm", "--human"])))

def _lorri_target(rest: list[str]) -> str:
    """First positional argument of lorri (the disk or image); the values of its options are skipped."""
    skip = False
    for a in rest:
        if skip:
            skip = False
        elif a in ("--reference", "--confirm-name", "--backup-dir"):
            skip = True
        elif not a.startswith("-"):
            return a
    return ""

def _py_module_cmd(script_path: Path, extra_args: list[str]) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--internal-run", script_path.stem, *extra_args]
    return [sys.executable, str(script_path), *extra_args]

def _run_child(cmd, **kw) -> int:
    """Run a child and wait for it to finish by itself.

    With Ctrl+C the signal reaches this launcher and the child at the same time. subprocess.run would give the child only 0.25 s and then
    kill it with SIGKILL, before it finishes cleaning up. Here the launcher does not react to SIGINT and waits; the child decides.
    """
    import signal
    # NOTE: not SIG_IGN. An ignored signal is inherited when the child is executed and Python does not install its Ctrl+C handler
    # if SIGINT already arrives ignored: the child could no longer be cancelled. An empty handler is reset on exec.
    old = signal.signal(signal.SIGINT, lambda *_a: None)
    try:
        rc = subprocess.run(cmd, **kw).returncode
    finally:
        signal.signal(signal.SIGINT, old)
    return 128 + (-rc) if rc < 0 else rc

for _st in (sys.stdout, sys.stderr):
    if _st is not None and hasattr(_st, "reconfigure"):
        try:
            _st.reconfigure(line_buffering=True, write_through=True)
        except Exception:
            pass
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

if os.name == "nt" and any(x in sys.argv for x in ("--flash", "--flash-clean", "--flash-nexus", "--flash-custom", "--update", "--update-sys", "--fix-checksum")) and "--dry-run" not in sys.argv and "--internal-run" not in sys.argv:
    sys.stderr.write("[EXPERIMENTAL - Windows] WARNING: Irreversible data loss and physical media damage risk (microSD/USB/drive). Linux is strongly recommended for valuable drives.\n")
    sys.stderr.flush()


def main() -> None:
    args = sys.argv[1:]
    if len(args) >= 2 and args[0] == "--internal-run":
        mod = args[1]
        sys.argv = [f"{mod}.py", *args[2:]]
        if mod == "iris":
            import iris; iris.main()
        elif mod == "goldendisk":
            import goldendisk; goldendisk.run_cli()
        elif mod == "fetch_release":
            import fetch_release; fetch_release.main()
        elif mod == "lorri":
            import lorri; sys.exit(lorri.main())
        return
    if not args:
        if getattr(sys, "frozen", False) or sys.stdin is None or not sys.stdin.isatty():
            sys.path.insert(0, str(ROOT_DIR / "gui"))
            from app import SondaApp
            SondaApp().mainloop()
            return
        interactive_menu()
        return

    if "--help" in args or "-h" in args:
        print_help()
        return

    if "--version" in args or "-v" in args:
        print(f"nexus-sonda {get_version()}")
        return

    out_json = "--json" in args

    if "--list-disks" in args:
        disks = list_physical_disks(include_system=("--include-system" in args))
        if out_json:
            print(json.dumps({"schema_version": 2, "status": "ok", "disks": disks}))
        else:
            for d in disks:
                print(f"{d['path']}\t{d['size_human']}\t{d['model']}\t{d['transport']}")
        return

    if "--diag" in args:
        i = args.index("--diag")
        if i + 1 >= len(args):
            sys.exit("Usage: --diag <device> [--bench-mib N]")
        dev_arg = args[i + 1]
        bench = 64
        if "--bench-mib" in args and args.index("--bench-mib") + 1 < len(args):
            try: bench = max(1, min(512, int(args[args.index("--bench-mib") + 1])))
            except ValueError: pass
        _elevate_if_needed()
        from ssr.diag import collect_diag
        text = json.dumps(collect_diag(dev_arg, bench, get_version()), indent=2)
        if "--out" in args and args.index("--out") + 1 < len(args):
            out_path = args[args.index("--out") + 1]
            with open(out_path, "w", encoding="utf-8", newline="\n") as fo:   # UTF-8 directly, without depending on the shell's redirection
                fo.write(text + "\n")
            print(f"[OK] Diagnostic report written to {out_path}", file=sys.stderr)
        print(text)
        sys.stdout.flush()
        return

    if "--gui" in args or not args:
        if getattr(sys, "frozen", False):
            sys.path.insert(0, str(ROOT_DIR / "gui"))
            from app import SondaApp
            SondaApp().mainloop()
            return
        if not GUI_APP.is_file():
            sys.exit("GUI module not found.")
        os.execv(sys.executable, [sys.executable, str(GUI_APP)])

    if "--launch-definitive" in args:
        if IS_WINDOWS:
            sys.exit("PSBBN Definitive launcher is only supported on Linux.")
        urls_f = ROOT_DIR / "share" / "urls.json"
        repo_url = ""
        if urls_f.is_file():
            try:
                repo_url = json.loads(urls_f.read_text(encoding="utf-8")).get("definitive", "")
            except Exception:
                repo_url = ""
        if not repo_url:
            prof_f = ROOT_DIR / "share" / "profiles" / "definitive.json"
            if prof_f.is_file():
                repo_slug = json.loads(prof_f.read_text(encoding="utf-8")).get("repo", "")
                if repo_slug:
                    repo_url = "https://" + "github.com" + repo_slug + ".git"
        def_dir = Path(os.environ.get("SONDA_DEF_DIR") or (Path.home() / ".cache" / "nexus-sonda" / "PSBBN-Definitive-English-Patch"))
        def_dir.parent.mkdir(parents=True, exist_ok=True)
        try:
            if (def_dir / ".git").is_dir():
                print(f"[INFO] Updating PSBBN Definitive in {def_dir}...")
                subprocess.run(["git", "-C", str(def_dir), "pull", chr(45)*2 + "ff-only"], check=False)
            else:
                print(f"[INFO] Cloning PSBBN Definitive into {def_dir}...")
                subprocess.run(["git", "clone", chr(45)*2 + "depth=1", repo_url, str(def_dir)], check=True)
            sh_cands = sorted(def_dir.glob("*.sh"))
            launcher = next((x for x in sh_cands if "psbbn" in x.name.lower()), sh_cands[0] if sh_cands else None)
            if not launcher:
                raise RuntimeError(f"No launcher script (.sh) found in {def_dir}")
            os.chmod(launcher, 0o755)
            rc = subprocess.run(["bash", str(launcher)], cwd=str(def_dir)).returncode
            input("\n[Nexus Sonda] Press Enter to close terminal...")
            sys.exit(rc)
        except Exception as ex:
            print(f"[ERROR] {ex}", file=sys.stderr)
            input("\n[Nexus Sonda] Press Enter to close terminal...")
            sys.exit(1)

    if "--detect" in args:
        idx = args.index("--detect")
        if idx + 1 >= len(args):
            sys.exit("Missing target for --detect")
        tgt = args[idx + 1]
        iris_args = ["--detect", tgt]
        if out_json:
            iris_args.append("--json")
        elif "--plain" in args:
            iris_args.append("--plain")
        if getattr(sys, "frozen", False):
            # Frozen executable: a child process does not inherit the redirected output (the exe is a windowed one),
            # so it runs in this same process, like the flash actions.
            sys.argv = ["iris.py", *iris_args]
            import iris
            iris.main()
            return
        sys.exit(subprocess.run(_py_module_cmd(IRIS_BIN, iris_args)).returncode)

    if "--lorri" in args:
        rest = [a for a in args if a != "--lorri"]
        tgt = _lorri_target(rest)
        if tgt and not os.path.isfile(tgt):       # reading a whole disk needs privileges; an image file does not
            _elevate_if_needed()
        if getattr(sys, "frozen", False):
            sys.argv = ["lorri.py", *rest]        # same process, like --detect: the redirected output is kept
            import lorri
            sys.exit(lorri.main())
        sys.exit(_run_child(_py_module_cmd(LORRI_BIN, rest)))

    # Forward flash/update/checksum actions directly to goldendisk.py
    action_flags = (
        "--flash-clean", "--flash", "--flash-nexus", "--flash-custom",
        "--update-sys", "--update", "--update-nexus", "--update-custom",
        "--fix-checksum", "--fix-nexus", "--fix-definitive",
    )
    if any(f in args for f in action_flags):
        if "--dry-run" not in args:
            _elevate_if_needed()
        os.environ["PYTHONUNBUFFERED"] = "1"
        for st in (sys.stdout, sys.stderr):
            if hasattr(st, "reconfigure"):
                try:
                    st.reconfigure(line_buffering=True)
                except Exception:
                    pass
        if getattr(sys, "frozen", False):
            sys.argv = ["goldendisk.py", *args]
            import goldendisk
            goldendisk.run_cli()
            return
        sys.exit(_run_child(_py_module_cmd(GD_BIN, list(args))))

    print(f"Unknown option: {args[0]}", file=sys.stderr)
    print_help()
    sys.exit(2)

if __name__ == "__main__":
    main()
