"""Safety net for the GUI's background threads.

No Tk is imported here: the window is passed in, so everything can be tested without a display.

Two things used to leave the window stuck with `busy` on and the close button disabled:
  * a worker thread that died on an exception (nothing caught it, nothing released `busy`);
  * a worker waiting on an Event that the main thread never set because its dialog failed or was closed with the "X".
`run_safely` and `ask_in_main` close both holes. `enable_crash_log` leaves a trace for what still goes wrong.
"""
import json
import os
import sys
import threading
import time
import traceback

_crash_file = None          # kept open for faulthandler (it needs a real file descriptor for as long as it is enabled)
_crash_path = None


def crash_log_path():
    return _crash_path


def append_log(text: str) -> None:
    """Append a timestamped block to the crash log. Best effort: never raises."""
    try:
        if _crash_file is not None:
            _crash_file.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {text.rstrip()}\n")
            _crash_file.flush()
    except Exception:
        pass


def enable_crash_log(directory, name: str = "gui-crash.log", max_bytes: int = 256 * 1024):
    """faulthandler (fatal signals and `kill -ABRT` dump every thread's stack) plus uncaught thread exceptions, into one file.

    Returns the path, or None if the file cannot be opened (the program then runs as before). The file is cut when it grows
    past `max_bytes`, so it never becomes a problem."""
    global _crash_file, _crash_path
    try:
        import faulthandler
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(str(directory), name)
        if os.path.isfile(path) and os.path.getsize(path) > max_bytes:
            os.remove(path)
        fh = open(path, "a", encoding="utf-8")
        if _crash_file is not None:
            faulthandler.disable()
            _crash_file.close()
        _crash_file, _crash_path = fh, path
        fh.write(f"\n=== started {time.strftime('%Y-%m-%d %H:%M:%S')} | Python {sys.version.split()[0]} ===\n")
        fh.flush()
        faulthandler.enable(file=fh, all_threads=True)
        previous = threading.excepthook

        def _hook(args):
            append_log(f"Uncaught exception in thread {getattr(args.thread, 'name', '?')}:\n"
                       + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
            previous(args)

        threading.excepthook = _hook
        return path
    except Exception:
        return None


def read_json_or(path, default):
    """Read a JSON file; a missing, empty or damaged file gives `default` (a profile problem must not stop the window from opening)."""
    try:
        return json.loads(open(path, encoding="utf-8").read())
    except (OSError, ValueError) as ex:
        append_log(f"Could not read {path}: {ex}")
        return default


def run_safely(window, fn, *args, log=None, on_error=None, **kwargs):
    """Run `fn(*args, **kwargs)` (meant for a worker thread) and never let it die silently.

    If it fails, the traceback goes to the crash log and to `log` (if given), and `on_error(message)` runs in the main thread
    through `window.after` (that is where `busy` is released and the user is told). Returns fn's result, or None on failure."""
    try:
        return fn(*args, **kwargs)
    except BaseException as ex:         # SystemExit and KeyboardInterrupt also end a thread silently
        tb = traceback.format_exc()
        msg = str(ex) or type(ex).__name__
        append_log(f"Worker {getattr(fn, '__name__', fn)} failed:\n{tb}")

        def _report():
            if log is not None:
                try:
                    log(f"[ERROR] worker failed: {msg}")
                except Exception:
                    pass
            if on_error is not None:
                on_error(msg)

        try:
            window.after(0, _report)
        except Exception:               # the window is already gone
            pass
        return None


def ask_in_main(window, fn, default=None, timeout=None):
    """Called from a worker thread: run `fn()` in the main thread and return its result.

    Unlike waiting on an Event that the callback has to set, the wait always ends: if `fn` raises, `default` is returned (and the
    traceback logged); if the window cannot take the request, `default` is returned at once; `timeout` (seconds, None = no limit)
    bounds the wait. Called from the main thread itself it just calls `fn()` (waiting there would block the very loop that has to run it)."""
    if threading.current_thread() is threading.main_thread():
        return fn()
    box = {"value": default}
    done = threading.Event()

    def _run():
        try:
            box["value"] = fn()
        except BaseException:
            append_log("A dialog asked for by a worker failed:\n" + traceback.format_exc())
        finally:
            done.set()

    try:
        window.after(0, _run)
    except Exception:
        return default
    if not done.wait(timeout):
        return default
    return box["value"]
