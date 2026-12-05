"""Dark ttk theme."""
import sys
from tkinter import font as tkfont
from tkinter import ttk

BG, PANEL, FIELD, BORDER = "#0b1220", "#121b2e", "#0e1626", "#263450"
FG, MUTED, ACCENT, ACCENT_HI = "#e6edf7", "#8a9ab8", "#2b7de9", "#4a95f5"
OK, WARN, ERR, CYAN = "#46d39a", "#f5b942", "#ff6b6b", "#5cc8ff"
SEVERITY_COLORS = {"critical": "#ff6b6b", "high": "#ff9f5a", "medium": "#f5b942",
                   "low": "#5cc8ff", "info": "#8a9ab8"}


def fonts(root):
    families = set(tkfont.families(root))
    pick = lambda options, fallback: next((f for f in options if f in families), fallback)
    ui = pick(["Segoe UI", "SF Pro Text", "Helvetica Neue", "Inter", "Ubuntu", "DejaVu Sans"], "TkDefaultFont")
    mono = pick(["Cascadia Mono", "Consolas", "Menlo", "Ubuntu Mono", "DejaVu Sans Mono"], "TkFixedFont")
    size = 12 if sys.platform == "darwin" else 10
    return {"ui": (ui, size), "bold": (ui, size, "bold"), "small": (ui, size - 1),
            "title": (ui, size + 8, "bold"), "big": (ui, size + 6, "bold"), "mono": (mono, size - 1)}


def apply(root):
    f = fonts(root)
    root.configure(bg=BG)
    for widget_class in ("Listbox", "Entry", "TCombobox*Listbox"):
        root.option_add(f"*{widget_class}.font", f["ui"])
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", FG)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=PANEL, foreground=FG, fieldbackground=FIELD, bordercolor=BORDER,
                    lightcolor=BORDER, darkcolor=BORDER, troughcolor=FIELD, focuscolor=ACCENT,
                    selectbackground=ACCENT, selectforeground="white", insertcolor=FG, font=f["ui"])
    style.configure("App.TFrame", background=BG)
    style.configure("App.TLabel", background=BG)
    style.configure("Title.TLabel", background=BG, font=f["title"])
    style.configure("Tag.TLabel", background=BG, foreground=CYAN)
    style.configure("Muted.TLabel", foreground=MUTED, font=f["small"])
    style.configure("Big.TLabel", font=f["big"])
    style.configure("Status.TLabel", background=FIELD, foreground=MUTED, padding=(10, 4), font=f["small"])
    style.configure("TLabelframe", background=PANEL, bordercolor=BORDER)
    style.configure("TLabelframe.Label", background=PANEL, foreground=CYAN, font=f["bold"])
    style.configure("TButton", padding=(10, 3), background=BORDER)
    style.map("TButton", background=[("disabled", FIELD), ("active", "#34476b")],
              foreground=[("disabled", MUTED)])
    style.configure("Accent.TButton", background=ACCENT, foreground="white", font=f["bold"])
    style.map("Accent.TButton", background=[("disabled", FIELD), ("active", ACCENT_HI)],
              foreground=[("disabled", MUTED)])
    for widget in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(widget, padding=3, arrowcolor=FG)
        style.map(widget, fieldbackground=[("readonly", FIELD)], foreground=[("readonly", FG)])
    for widget in ("TCheckbutton", "TRadiobutton"):
        style.configure(widget, indicatorbackground=FIELD, indicatorforeground="white")
        style.map(widget, background=[("active", PANEL)],
                  indicatorbackground=[("selected", ACCENT)])
    style.configure("TNotebook", background=BG, borderwidth=0)
    style.configure("TNotebook.Tab", padding=(14, 5), background=BG, foreground=MUTED)
    style.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", FG)])
    line = tkfont.Font(root=root, font=f["ui"]).metrics("linespace")
    style.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=FG, rowheight=line + 6)
    style.configure("Treeview.Heading", background=BORDER, font=f["bold"])
    style.map("Treeview", background=[("selected", ACCENT)])
    style.configure("TScrollbar", background=BORDER, arrowcolor=FG)
    style.map("TScrollbar", background=[("disabled", PANEL), ("active", "#34476b")],
              arrowcolor=[("disabled", MUTED)])
    style.configure("TPanedwindow", background=BG)
    return f
