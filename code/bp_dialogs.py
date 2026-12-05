"""Modal dialogs: main entry point picker and skill editor."""
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import bp_theme as theme
from lib import scanner


def _modal(parent, title, width, height):
    window = tk.Toplevel(parent)
    window.title(title)
    window.configure(bg=theme.PANEL)
    window.transient(parent)
    x = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
    y = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 3)
    window.geometry(f"{width}x{height}+{x}+{y}")
    window.bind("<Escape>", lambda _e: window.destroy())
    return window


def _show(window):
    window.wait_visibility()
    window.grab_set()
    window.wait_window()


def select_entry_point(parent, root_folder: Path, current: str = "") -> str:
    """Return a project-relative path, or '' if the user cancels."""
    window = _modal(parent, "Select Main Entry Point", 480, 420)
    chosen = tk.StringVar(window, "")
    frame = ttk.Frame(window, padding=14)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="Which file starts your application?").pack(anchor="w")
    ttk.Label(frame, text="Files in the project root, likely entry points first.",
              style="Muted.TLabel").pack(anchor="w", pady=(0, 8))
    buttons = ttk.Frame(frame)
    buttons.pack(side="bottom", fill="x", pady=(10, 0))
    box = tk.Listbox(frame, bg=theme.FIELD, fg=theme.FG, selectbackground=theme.ACCENT,
                     highlightthickness=0, borderwidth=0, activestyle="none", exportselection=False)
    scroll = ttk.Scrollbar(frame, command=box.yview)
    box.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    box.pack(side="left", fill="both", expand=True)
    names = scanner.root_files(root_folder)
    for name in names:
        box.insert("end", name)
    if names:
        index = names.index(current) if current in names else 0
        box.selection_set(index)
        box.see(index)

    def accept(_event=None):
        if box.curselection():
            chosen.set(box.get(box.curselection()[0]))
            window.destroy()

    def browse():
        path = filedialog.askopenfilename(parent=window, initialdir=str(root_folder),
                                          title="Select Main Entry Point")
        if not path:
            return
        try:
            chosen.set(Path(path).resolve().relative_to(root_folder.resolve()).as_posix())
        except ValueError:
            messagebox.showerror("Outside project", "Pick a file inside the project folder.", parent=window)
            return
        window.destroy()

    box.bind("<Double-Button-1>", accept)
    window.bind("<Return>", accept)
    ttk.Button(buttons, text="Browse subfolders...", command=browse).pack(side="left")
    ttk.Button(buttons, text="Use this file", style="Accent.TButton", command=accept).pack(side="right")
    ttk.Button(buttons, text="Cancel", command=window.destroy).pack(side="right", padx=6)
    box.focus_set()
    _show(window)
    return chosen.get()


def edit_skill(parent, title: str, content: str, mono) -> str | None:
    """Return the new Markdown, or None if cancelled."""
    window = _modal(parent, title, 760, 540)
    result: list[str] = []
    frame = ttk.Frame(window, padding=12)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="Markdown. The first '# ' line is the skill's name.",
              style="Muted.TLabel").pack(anchor="w", pady=(0, 6))
    buttons = ttk.Frame(frame)
    buttons.pack(side="bottom", fill="x", pady=(10, 0))
    text = tk.Text(frame, wrap="word", undo=True, bg=theme.FIELD, fg=theme.FG, insertbackground=theme.FG,
                   font=mono, borderwidth=0, padx=8, pady=8)
    scroll = ttk.Scrollbar(frame, command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    text.pack(side="left", fill="both", expand=True)
    text.insert("1.0", content)
    text.edit_reset()

    def save():
        value = text.get("1.0", "end").strip()
        if not value:
            messagebox.showerror("Empty skill", "A skill needs some content.", parent=window)
            return
        result.append(value)
        window.destroy()

    ttk.Button(buttons, text="Save", style="Accent.TButton", command=save).pack(side="right")
    ttk.Button(buttons, text="Cancel", command=window.destroy).pack(side="right", padx=6)
    text.focus_set()
    _show(window)
    return result[0] if result else None
