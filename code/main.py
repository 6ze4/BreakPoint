"""BreakPoint entry point. 'Can your app survive?' by A&M Team."""
import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE_DIR.parent))  # for `lib`
sys.path.insert(0, str(CODE_DIR))         # for the bp_* UI modules


def main() -> None:
    import tkinter as tk
    from tkinter import messagebox

    if sys.platform == "win32":
        import ctypes
        # Gives BreakPoint its own taskbar icon instead of Python's.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AMTeam.BreakPoint")
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk(className="BreakPoint")
    try:
        from bp_app import BreakPointApp
        BreakPointApp(root)
    except Exception as exc:  # show startup failures even when there is no console
        messagebox.showerror("BreakPoint could not start", f"{type(exc).__name__}: {exc}")
        raise
    root.mainloop()


if __name__ == "__main__":
    main()
