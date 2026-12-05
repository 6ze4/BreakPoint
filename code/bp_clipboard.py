"""Reliable clipboard and editing support for text entry fields."""
import sys
import tkinter as tk

# Physical key codes, used when the active layout does not produce a Latin letter.
_KEYCODES = {"win32": {65: "a", 67: "c", 86: "v", 88: "x"},
             "linux": {38: "a", 54: "c", 55: "v", 53: "x"}}


def shortcut_letter(keysym: str, keycode: int, platform: str = sys.platform) -> str:
    """Return 'a', 'c', 'v', 'x' or '' for a key pressed together with Ctrl / Cmd."""
    if len(keysym) == 1 and keysym.isascii() and keysym.isalpha():
        # A Latin layout: trust the letter (AZERTY, Dvorak... move keys around).
        letter = keysym.lower()
        return letter if letter in "acvx" else ""
    return _KEYCODES.get(platform, {}).get(keycode, "")


def _selection(entry) -> str:
    if not entry.selection_present():
        return ""
    return entry.get()[entry.index("sel.first"):entry.index("sel.last")]


def _clipboard(entry) -> str:
    for options in ({"type": "UTF8_STRING"}, {}):
        try:
            text = entry.clipboard_get(**options)
        except tk.TclError:
            continue
        # Keys, URLs and model IDs are single-line; drop stray newlines and spaces.
        return "".join(line.strip() for line in text.splitlines())
    return ""


def select_all(entry):
    entry.selection_range(0, "end")
    entry.icursor("end")


def copy(entry):
    text = _selection(entry)
    if text:  # never wipe the clipboard when nothing is selected
        entry.clipboard_clear()
        entry.clipboard_append(text)


def cut(entry):
    if entry.selection_present():
        copy(entry)
        entry.delete("sel.first", "sel.last")


def paste(entry) -> bool:
    """Insert at the cursor, replacing any selection."""
    text = _clipboard(entry)
    if not text:
        return False
    if entry.selection_present():
        entry.icursor("sel.first")
        entry.delete("sel.first", "sel.last")
    entry.insert("insert", text)
    entry.xview(entry.index("insert"))
    return True


def paste_replace(entry) -> bool:
    """Replace the whole field (the 'Paste' button). An empty clipboard changes nothing."""
    text = _clipboard(entry)
    if not text:
        return False
    entry.delete(0, "end")
    entry.insert(0, text)
    entry.focus_set()
    return True


ACTIONS = {"a": select_all, "c": copy, "x": cut, "v": paste}


def enable_editing(entry, menu_colors: dict | None = None):
    """Add Ctrl/Cmd shortcuts and a right-click menu to an entry."""

    def on_shortcut(event):
        # Ctrl+Alt is AltGr on Windows and must keep typing characters.
        alt_mask = 0x20000 if sys.platform == "win32" else 0x8
        if sys.platform != "darwin" and event.state & alt_mask:
            return None
        letter = shortcut_letter(event.keysym, event.keycode)
        if not letter:
            return None
        ACTIONS[letter](entry)
        return "break"  # stops Tk's own binding, so nothing is pasted twice

    entry.bind("<Control-KeyPress>", on_shortcut)
    if sys.platform == "darwin":
        entry.bind("<Command-KeyPress>", on_shortcut)

    menu = tk.Menu(entry, tearoff=False, **(menu_colors or {}))
    for label, action in (("Paste", paste), ("Copy", copy), ("Cut", cut)):
        menu.add_command(label=label, command=lambda a=action: a(entry))
    menu.add_separator()
    menu.add_command(label="Select All", command=lambda: select_all(entry))

    def popup(event):
        entry.focus_set()
        state = "normal" if entry.selection_present() else "disabled"
        menu.entryconfigure("Copy", state=state)
        menu.entryconfigure("Cut", state=state)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    if sys.platform == "darwin":
        entry.bind("<Button-2>", popup)
        entry.bind("<Control-Button-1>", popup)
    entry.bind("<Button-3>", popup)
    entry.context_menu = menu
    return entry
