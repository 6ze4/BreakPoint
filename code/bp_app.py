"""Main window. Long operations run in worker threads and report through a queue."""
import queue
import threading
import tkinter as tk
import traceback
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import quote

import bp_clipboard as clipboard
import bp_dialogs as dialogs
import bp_theme as theme
from lib import __version__, auditor, config as cfg, loadtest, paths, report, scanner, skills as skillstore
from lib.preview import PreviewServer
from lib.secretstore import mask, reveal

NEW_SKILL = "# My Custom Skill\n\nDescribe the risk.\n\n## Look for\n- ...\n\n## Recommended fix\n...\n"


class BreakPointApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.fonts = theme.apply(root)
        self.events: queue.Queue = queue.Queue()
        self.cancel = threading.Event()
        self.worker: threading.Thread | None = None
        self.preview = PreviewServer()
        self.scan = None
        self.chunks: list = []
        self.estimate_job = 0
        self.last_scan_message = None
        self.findings: list = []
        self.report_markdown = ""
        self.config, config_warning = cfg.load_config()
        self.skills: list = []
        self.skill_vars: dict = {}

        root.title("BreakPoint - Can your app survive?")
        width = min(1280, root.winfo_screenwidth() - 40)
        height = min(880, root.winfo_screenheight() - 80)
        root.geometry(f"{width}x{height}")
        root.minsize(min(1040, width), min(700, height))
        self._set_icon()
        self._build()

        self.log("INIT", "Loading configuration...")
        if config_warning:
            self.log("INIT", config_warning, "warn")
        self.log("INIT", f"Provider: {self.config.provider}, model: {self.config.model}, "
                         f"API key: {mask(self.config.api_key())}")
        self.reload_skills(announce=True)
        self._load_model_fields()
        self.url_var.set(self.config.last_url)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(80, self._drain)

    # ---------------------------------------------------------------- layout
    def _set_icon(self):
        try:
            self.icons = [tk.PhotoImage(file=str(paths.ASSETS / f"icon_{s}.png")) for s in (256, 64, 32)]
            self.root.iconphoto(True, *self.icons)
        except tk.TclError:
            self.icons = []

    def _build(self):
        header = ttk.Frame(self.root, style="App.TFrame", padding=(14, 8, 14, 4))
        header.pack(fill="x")
        if self.icons:
            ttk.Label(header, image=self.icons[1], style="App.TLabel").pack(side="left", padx=(0, 10))
        titles = ttk.Frame(header, style="App.TFrame")
        titles.pack(side="left")
        ttk.Label(titles, text="BreakPoint", style="Title.TLabel").pack(anchor="w")
        ttk.Label(titles, text="Can your app survive?", style="Tag.TLabel").pack(anchor="w")
        ttk.Label(header, text=f"v{__version__}  ·  A&M Team", style="App.TLabel",
                  foreground=theme.MUTED).pack(side="right")

        status = ttk.Frame(self.root, style="App.TFrame")
        status.pack(side="bottom", fill="x")
        self.status_var = tk.StringVar(value="Ready")
        self.progress = ttk.Progressbar(status, mode="indeterminate", length=140)
        self.status_label = ttk.Label(status, textvariable=self.status_var, style="Status.TLabel")
        self.status_label.pack(fill="x")

        split = ttk.Panedwindow(self.root, orient="vertical")
        split.pack(fill="both", expand=True, padx=10, pady=(4, 6))
        top = ttk.Frame(split, style="App.TFrame")
        split.add(top, weight=3)
        left = ttk.Frame(top, style="App.TFrame", width=390)
        left.pack(side="left", fill="y", padx=(0, 8))
        self._build_model(left)
        self._build_skills(left)
        self.tabs = ttk.Notebook(top)
        self.tabs.pack(side="left", fill="both", expand=True)
        self._build_audit()
        self._build_load()
        self._build_report()
        console = ttk.Labelframe(split, text="Live Console", padding=6)
        split.add(console, weight=1)
        self._build_console(console)

    def _build_model(self, parent):
        box = ttk.Labelframe(parent, text="Model Configuration", padding=8)
        box.pack(fill="x")
        box.columnconfigure(1, weight=1)
        self.provider_var, self.url_base_var = tk.StringVar(), tk.StringVar()
        self.model_var, self.key_var = tk.StringVar(), tk.StringVar()
        for row, label in enumerate(("API Provider", "API Key", "Base URL", "Model")):
            ttk.Label(box, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=2)
        selector = ttk.Combobox(box, textvariable=self.provider_var, state="readonly",
                                values=list(cfg.PROVIDERS), width=20)
        selector.grid(row=0, column=1, columnspan=2, sticky="ew", pady=2)
        selector.bind("<<ComboboxSelected>>", lambda _e: self._provider_selected())
        colors = {"bg": theme.FIELD, "fg": theme.FG, "activebackground": theme.ACCENT,
                  "activeforeground": "white", "disabledforeground": theme.MUTED}
        entries = []
        for row, variable, show in ((1, self.key_var, "•"), (2, self.url_base_var, ""), (3, self.model_var, "")):
            entry = ttk.Entry(box, textvariable=variable, show=show, width=20)
            entry.grid(row=row, column=1, columnspan=2 if row == 3 else 1, sticky="ew", pady=2)
            entries.append(clipboard.enable_editing(entry, colors))
        self.key_entry, self.url_entry, self.model_entry = entries
        for row, entry, name in ((1, self.key_entry, "API Key"), (2, self.url_entry, "Base URL")):
            ttk.Button(box, text="Paste", width=6,
                       command=lambda e=entry, n=name: self._paste_into(e, n)).grid(row=row, column=2, padx=(6, 0))
        ttk.Button(box, text="Save settings", command=self.save_settings).grid(
            row=4, column=1, columnspan=2, sticky="e", pady=(4, 0))
        self.chunk_size = None
        self.url_base_var.trace_add("write", lambda *_: self._chunk_size_may_have_changed())

    def _paste_into(self, entry, name: str):
        if not clipboard.paste_replace(entry):
            self.log("CONFIG", f"Nothing to paste into {name}: the clipboard has no text.", "warn")

    def _build_skills(self, parent):
        box = ttk.Labelframe(parent, text="Skills", padding=8)
        box.pack(fill="both", expand=True, pady=(8, 0))
        buttons = ttk.Frame(box)
        buttons.pack(side="bottom", fill="x", pady=(6, 0))
        for text, command in (("Add", self.add_skill), ("Edit", self.edit_skill), ("Remove", self.remove_skill),
                              ("All", lambda: self.set_all(True)), ("None", lambda: self.set_all(False))):
            ttk.Button(buttons, text=text, width=6, command=command).pack(side="left", padx=(0, 4))
        canvas = tk.Canvas(box, bg=theme.PANEL, highlightthickness=0, height=120, width=360)
        scroll = ttk.Scrollbar(box, command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        self.skill_frame = ttk.Frame(canvas)
        window = canvas.create_window((0, 0), window=self.skill_frame, anchor="nw")
        self.skill_frame.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window, width=e.width))
        self.skill_canvas = canvas
        self.selected_skill = tk.StringVar()
        for event, step in (("<MouseWheel>", None), ("<Button-4>", -1), ("<Button-5>", 1)):
            self.root.bind_all(event, lambda e, s=step: self._wheel(e, s), add="+")

    def _wheel(self, event, step):
        if str(event.widget).startswith(str(self.skill_canvas)):
            if self.skill_frame.winfo_height() > self.skill_canvas.winfo_height():
                self.skill_canvas.yview_scroll(step or (-1 if event.delta > 0 else 1), "units")

    def _build_audit(self):
        tab = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(tab, text="Project Audit")
        tab.columnconfigure(1, weight=1)
        self.project_var, self.entry_var = tk.StringVar(), tk.StringVar()
        ttk.Label(tab, text="Project folder").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Entry(tab, textvariable=self.project_var, state="readonly").grid(row=0, column=1, sticky="ew", padx=8)
        ttk.Button(tab, text="Choose folder...", command=self.choose_project).grid(row=0, column=2, sticky="ew")
        ttk.Label(tab, text="Main entry point").grid(row=1, column=0, sticky="w", pady=3)
        self.entry_box = ttk.Combobox(tab, textvariable=self.entry_var, state="readonly")
        self.entry_box.grid(row=1, column=1, sticky="ew", padx=8)
        self.entry_box.bind("<<ComboboxSelected>>", lambda _e: self.rescan())
        ttk.Button(tab, text="Select...", command=self.choose_entry).grid(row=1, column=2, sticky="ew")

        card = ttk.Labelframe(tab, text="Approximate Token Estimate (input)", padding=10)
        card.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(10, 8))
        self.estimate_vars = [tk.StringVar(value="-") for _ in range(3)]
        for column, label in enumerate(("File Reading Tokens", "Skills Execution Tokens", "Total Estimated Tokens")):
            card.columnconfigure(column, weight=1)
            ttk.Label(card, textvariable=self.estimate_vars[column], style="Big.TLabel").grid(row=0, column=column)
            ttk.Label(card, text=label, style="Muted.TLabel").grid(row=1, column=column)
        self.estimate_note = tk.StringVar(value="Choose a project folder to calculate.")
        ttk.Label(card, textvariable=self.estimate_note, style="Muted.TLabel").grid(
            row=2, column=0, columnspan=3, pady=(6, 0))

        options = ttk.Frame(tab)
        options.grid(row=3, column=0, columnspan=3, sticky="w")
        self.use_ai_var, self.registry_var = tk.BooleanVar(value=True), tk.BooleanVar(value=False)
        ttk.Checkbutton(options, text="AI review with the configured model", variable=self.use_ai_var).pack(side="left")
        ttk.Checkbutton(options, text="Verify package names on npm / PyPI (online)",
                        variable=self.registry_var).pack(side="left", padx=14)

        actions = ttk.Frame(tab)
        actions.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.audit_button = ttk.Button(actions, text="Run Security Audit", style="Accent.TButton",
                                       command=self.start_audit)
        self.audit_button.pack(side="left")
        self.audit_stop = ttk.Button(actions, text="Stop", command=self.stop, state="disabled")
        self.audit_stop.pack(side="left", padx=6)
        self.preview_button = ttk.Button(actions, text="Start static preview", command=self.toggle_preview)
        self.preview_button.pack(side="left", padx=(20, 6))
        self.open_button = ttk.Button(actions, text="Open", command=self.open_preview, state="disabled")
        self.open_button.pack(side="left")
        self.preview_var = tk.StringVar()
        ttk.Label(actions, textvariable=self.preview_var, style="Muted.TLabel").pack(side="left", padx=8)

    def _build_load(self):
        tab = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(tab, text="Load & Resilience")
        tab.columnconfigure(1, weight=1)
        self.url_var = tk.StringVar()
        self.requests_var, self.concurrency_var = tk.StringVar(value="100"), tk.StringVar(value="10")
        self.ramp_var = tk.BooleanVar(value=False)
        fields = [("Local URL", ttk.Entry(tab, textvariable=self.url_var)),
                  (f"Requests (max {loadtest.MAX_REQUESTS})",
                   ttk.Spinbox(tab, textvariable=self.requests_var, from_=1, to=loadtest.MAX_REQUESTS, increment=50, width=10)),
                  (f"Concurrency (max {loadtest.MAX_CONCURRENCY})",
                   ttk.Spinbox(tab, textvariable=self.concurrency_var, from_=1, to=loadtest.MAX_CONCURRENCY, width=10))]
        for row, (label, widget) in enumerate(fields):
            ttk.Label(tab, text=label).grid(row=row, column=0, sticky="w", pady=3, padx=(0, 10))
            widget.grid(row=row, column=1, sticky="ew" if row == 0 else "w")
        ttk.Checkbutton(tab, text="Ramp up concurrency to find the breaking point", variable=self.ramp_var).grid(
            row=3, column=1, sticky="w", pady=4)
        actions = ttk.Frame(tab)
        actions.grid(row=4, column=0, columnspan=2, sticky="w", pady=8)
        self.load_button = ttk.Button(actions, text="Run Load Test", style="Accent.TButton", command=self.start_load)
        self.load_button.pack(side="left")
        self.load_stop = ttk.Button(actions, text="Stop", command=self.stop, state="disabled")
        self.load_stop.pack(side="left", padx=6)
        self.verdict_var = tk.StringVar(value="")
        self.verdict_label = ttk.Label(tab, textvariable=self.verdict_var, style="Big.TLabel", wraplength=700)
        self.verdict_label.grid(row=5, column=0, columnspan=2, sticky="w", pady=6)
        ttk.Label(tab, style="Muted.TLabel", wraplength=700, justify="left",
                  text="Sends GET requests to this computer only. Start your own app first. Use a test setup: "
                       "heavy load can trigger side effects or fill logs.").grid(row=6, column=0, columnspan=2, sticky="w")

    def _build_report(self):
        tab = ttk.Frame(self.tabs, padding=8)
        self.tabs.add(tab, text="Report")
        bar = ttk.Frame(tab)
        bar.pack(fill="x")
        self.summary_var = tk.StringVar(value="No audit yet.")
        self.export_button = ttk.Button(bar, text="Export Markdown...", command=self.export_report, state="disabled")
        self.export_button.pack(side="right")
        self.summary_label = ttk.Label(bar, textvariable=self.summary_var, wraplength=600)
        self.summary_label.pack(side="left")
        panes = ttk.Panedwindow(tab, orient="vertical")
        panes.pack(fill="both", expand=True, pady=(6, 0))
        table = ttk.Frame(panes)
        columns = ("severity", "location", "title", "source")
        self.tree = ttk.Treeview(table, columns=columns, show="headings", height=5)
        for name, width, stretch in (("severity", 80, False), ("location", 190, False),
                                     ("title", 340, True), ("source", 70, False)):
            self.tree.heading(name, text=name.title())
            self.tree.column(name, width=width, stretch=stretch)
        for level, color in theme.SEVERITY_COLORS.items():
            self.tree.tag_configure(level, foreground=color)
        scroll = ttk.Scrollbar(table, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._show_finding)
        panes.add(table, weight=3)
        self.detail = tk.Text(panes, height=5, wrap="word", bg=theme.FIELD, fg=theme.FG, borderwidth=0,
                              font=self.fonts["ui"], padx=8, pady=6, state="disabled")
        self.detail.tag_configure("head", font=self.fonts["bold"], foreground=theme.CYAN)
        panes.add(self.detail, weight=2)

    def _build_console(self, parent):
        bar = ttk.Frame(parent)
        bar.pack(side="right", fill="y", padx=(6, 0))
        ttk.Button(bar, text="Clear", width=6, command=self.clear_console).pack(side="top")
        self.console = tk.Text(parent, height=9, wrap="word", bg="#060a13", fg=theme.FG, font=self.fonts["mono"],
                               borderwidth=0, padx=8, pady=6, state="disabled")
        scroll = ttk.Scrollbar(parent, command=self.console.yview)
        self.console.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.console.pack(side="left", fill="both", expand=True)
        for tag, color in (("info", theme.FG), ("ok", theme.OK), ("warn", theme.WARN), ("error", theme.ERR),
                           ("dim", theme.MUTED), ("prefix", theme.CYAN), ("time", "#556583")):
            self.console.tag_configure(tag, foreground=color)

    # ---------------------------------------------------------------- console and threads
    def log(self, area: str, message: str, level: str = "info"):
        """UI thread only."""
        self.console.configure(state="normal")
        follow = self.console.yview()[1] > 0.99
        self.console.insert("end", f"{datetime.now():%H:%M:%S} ", "time")
        self.console.insert("end", f"[{area}] ", "prefix")
        self.console.insert("end", message + "\n", level)
        extra = int(self.console.index("end-1c").split(".")[0]) - 5000
        if extra > 0:
            self.console.delete("1.0", f"{extra + 1}.0")
        self.console.configure(state="disabled")
        if follow:
            self.console.see("end")

    def clear_console(self):
        self.console.configure(state="normal")
        self.console.delete("1.0", "end")
        self.console.configure(state="disabled")

    def post(self, func, *args):
        """Safe from any thread: run func on the UI thread."""
        self.events.put((func, args))

    def _drain(self):
        try:
            for _ in range(300):
                func, args = self.events.get_nowait()
                try:
                    func(*args)
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        self.root.after(80, self._drain)

    def _start(self, name: str, job):
        self.cancel = threading.Event()
        for button in (self.audit_button, self.load_button):
            button.configure(state="disabled")
        for button in (self.audit_stop, self.load_stop):
            button.configure(state="normal")
        self.progress.pack(side="right", padx=8, before=self.status_label)
        self.progress.start(12)
        self.status_var.set(f"{name} running...")

        def runner():
            try:
                job(self.cancel)
            except Exception as exc:
                traceback.print_exc()
                self.post(self.log, "ERROR", f"{name} failed: {type(exc).__name__}: {exc}", "error")
            finally:
                self.post(self._finished, name)

        self.worker = threading.Thread(target=runner, daemon=True)
        self.worker.start()

    def _finished(self, name):
        for button in (self.audit_button, self.load_button):
            button.configure(state="normal")
        for button in (self.audit_stop, self.load_stop):
            button.configure(state="disabled")
        self.progress.stop()
        self.progress.pack_forget()
        self.status_var.set(f"{name} stopped." if self.cancel.is_set() else f"{name} finished.")

    def busy(self) -> bool:
        return bool(self.worker and self.worker.is_alive())

    def stop(self):
        self.cancel.set()
        self.status_var.set("Stopping after the current request...")

    # ---------------------------------------------------------------- settings
    def _load_model_fields(self):
        """Fill the form from disk. Only called once, at startup."""
        self.provider_var.set(self.config.provider)
        self.url_base_var.set(self.config.base_url)
        self.model_var.set(self.config.model)
        self.key_var.set(self.config.api_key())

    def _provider_selected(self):
        """Only fills an empty Base URL. Never touches anything the user entered."""
        name, url = self.provider_var.get(), self.url_base_var.get().strip()
        default = cfg.PROVIDERS[name]["base_url"]
        if not url:
            self.url_base_var.set(default)
        elif default and any(other != name and p["base_url"] and cfg.origin(p["base_url"]) == cfg.origin(url)
                             for other, p in cfg.PROVIDERS.items()):
            self.log("CONFIG", f"Base URL kept: {url}. For the {name} default, clear Base URL "
                               f"and select {name} again.", "warn")
        self.rescan()

    def _chunk_size_may_have_changed(self):
        provider = self.provider_var.get()
        if provider in cfg.PROVIDERS:
            size = cfg.chunk_tokens(provider, self.url_base_var.get())
            if size != self.chunk_size:
                self.chunk_size = size
                self.rescan()

    def save_settings(self, quiet: bool = False) -> bool:
        name, url, key = self.provider_var.get(), self.url_base_var.get().strip(), self.key_var.get().strip()
        try:
            cfg.check_base_url(url, bool(key))
            old = self.config
            if key and old.key_origin and cfg.origin(url) != old.key_origin and key == reveal(old.api_key_protected):
                if not messagebox.askyesno("Send key to a new server?",
                                           f"The Base URL changed. Use the saved API key with\n{cfg.origin(url)} ?"):
                    return False
            self.config.set_model_settings(name, url, self.model_var.get(), key)
            cfg.save_config(self.config)
        except (ValueError, OSError) as exc:
            messagebox.showerror("Settings not saved", str(exc))
            return False
        if not quiet:
            self.log("CONFIG", f"Saved {name} / {self.model_var.get()} (key {mask(key)}).", "ok")
        return True

    # ---------------------------------------------------------------- skills
    def reload_skills(self, announce=False):
        self.skills = skillstore.load_skills()
        for child in self.skill_frame.winfo_children():
            child.destroy()
        self.skill_vars = {}
        ids = [s.id for s in self.skills]
        if self.selected_skill.get() not in ids:
            self.selected_skill.set(ids[0] if ids else "")
        for skill in self.skills:
            row = ttk.Frame(self.skill_frame)
            row.pack(fill="x")
            var = tk.BooleanVar(value=skill.enabled)
            self.skill_vars[skill.id] = var
            ttk.Checkbutton(row, variable=var, command=self.toggle_skills).pack(side="left")
            # Clicking the name picks the skill for Edit / Remove.
            ttk.Radiobutton(row, text=skill.title, value=skill.id, variable=self.selected_skill,
                            style="Skill.TRadiobutton").pack(side="left", fill="x", expand=True)
        style = ttk.Style(self.root)
        style.layout("Skill.TRadiobutton", [("Radiobutton.padding", {"sticky": "nswe", "children": [
            ("Radiobutton.label", {"sticky": "nswe"})]})])
        style.configure("Skill.TRadiobutton", padding=(4, 1))
        style.map("Skill.TRadiobutton", foreground=[("selected", theme.CYAN)],
                  background=[("selected", theme.BORDER), ("active", theme.FIELD)])
        if announce:
            builtin = sum(s.id in skillstore.BUILTIN_IDS for s in self.skills)
            custom = len(self.skills) - builtin
            self.log("SKILLS", f"Loaded {builtin} default skills" + (f" and {custom} custom." if custom else "."))
        self.update_estimate()

    def toggle_skills(self):
        for skill in self.skills:
            skill.enabled = self.skill_vars[skill.id].get()
        skillstore.save_enabled(self.skills)
        self.log("SKILLS", f"{sum(s.enabled for s in self.skills)} of {len(self.skills)} skills enabled.", "dim")
        self.update_estimate()

    def set_all(self, value: bool):
        for var in self.skill_vars.values():
            var.set(value)
        self.toggle_skills()

    def _picked_skill(self):
        return next((s for s in self.skills if s.id == self.selected_skill.get()), None)

    def add_skill(self):
        content = dialogs.edit_skill(self.root, "New skill", NEW_SKILL, self.fonts["mono"])
        if content:
            name = content.splitlines()[0].lstrip("# ")
            skillstore.write_skill(skillstore.new_skill_id(name), content)
            self.log("SKILLS", f"Added skill '{name}'.", "ok")
            self.reload_skills()

    def edit_skill(self):
        skill = self._picked_skill()
        if skill:
            content = dialogs.edit_skill(self.root, f"Edit: {skill.title}", skill.content, self.fonts["mono"])
            if content:
                skillstore.write_skill(skill.id, content)
                self.log("SKILLS", f"Saved skill '{skill.title}'.", "ok")
                self.reload_skills()

    def remove_skill(self):
        skill = self._picked_skill()
        if skill and messagebox.askyesno("Remove skill", f"Delete '{skill.title}' ({skill.path.name})?"):
            skillstore.remove_skill(skill)
            self.log("SKILLS", f"Removed skill '{skill.title}'.", "warn")
            self.reload_skills()

    def enabled_skills(self):
        return [s for s in self.skills if s.enabled]

    # ---------------------------------------------------------------- project and estimate
    def choose_project(self):
        folder = filedialog.askdirectory(title="Select Project Folder", mustexist=True,
                                         initialdir=self.config.last_project or str(Path.home()))
        if folder:
            self.set_project(folder)

    def set_project(self, folder: str, ask_entry: bool = True):
        root = Path(folder).resolve()
        try:
            names = scanner.root_files(root)
        except OSError as exc:
            messagebox.showerror("Cannot open folder", str(exc))
            return
        self.preview_stop()
        self.project_var.set(str(root))
        self.entry_var.set("")
        self.entry_box.configure(values=names)
        self.config.last_project = str(root)
        try:
            cfg.save_config(self.config)
        except OSError as exc:
            self.log("CONFIG", f"Could not save settings: {exc}", "warn")
        self.log("PROJECT_AUDIT", f"Selected project: {root}")
        self.rescan()
        if ask_entry:
            self.choose_entry()

    def choose_entry(self):
        if not self.project_var.get():
            messagebox.showinfo("No project", "Choose a project folder first.")
            return
        entry = dialogs.select_entry_point(self.root, Path(self.project_var.get()), self.entry_var.get())
        if entry:
            self.entry_var.set(entry)
            self.log("PROJECT_AUDIT", f"Main entry point: {entry}")
            self.rescan()

    def rescan(self):
        """Read the project in the background, then refresh the estimate."""
        folder = getattr(self, "project_var", None) and self.project_var.get()
        if not folder:
            return
        self.estimate_job += 1
        job, entry, provider = self.estimate_job, self.entry_var.get(), self.provider_var.get()
        size = cfg.chunk_tokens(provider, self.url_base_var.get())
        self.scan = None
        for var in self.estimate_vars:
            var.set("...")
        self.estimate_note.set("Reading project files...")

        def work():
            try:
                scan = scanner.scan_project(folder, entry)
                chunks = auditor.make_chunks(scan, size)
                self.post(self._scanned, job, scan, chunks)
            except Exception as exc:
                self.post(self.estimate_note.set, f"Could not read project: {exc}")

        threading.Thread(target=work, daemon=True).start()

    def _scanned(self, job, scan, chunks):
        if job == self.estimate_job:
            self.scan, self.chunks = scan, chunks
            self.update_estimate()
            message = (f"Found project type: {scan.project_type} "
                       f"({len(scan.files)} readable files, {len(scan.skipped)} skipped).")
            if (str(scan.root), message) != self.last_scan_message:
                self.last_scan_message = (str(scan.root), message)
                self.log("PROJECT_AUDIT", message, "dim")

    def update_estimate(self):
        if not self.scan:
            return
        estimate = auditor.estimate_tokens(self.chunks, self.enabled_skills())
        for var, value in zip(self.estimate_vars, (estimate.file_tokens, estimate.skill_tokens, estimate.total)):
            var.set(f"≈ {value:,}")
        self.estimate_note.set(
            f"{len(self.scan.files)} files · {len(self.enabled_skills())} skills · {estimate.requests} API request(s)"
            " · output tokens are billed on top · about 3.5 characters per token")

    # ---------------------------------------------------------------- preview
    def toggle_preview(self):
        if self.preview.url:
            self.preview_stop()
            return
        folder = self.project_var.get()
        if not folder:
            messagebox.showinfo("No project", "Choose a project folder first.")
            return
        entry = self.entry_var.get()
        if entry.lower().endswith((".html", ".htm")):
            folder_path, page = (Path(folder) / entry).parent, Path(entry).name
        else:
            folder_path, page = Path(folder), ""
        try:
            url = self.preview.start(str(folder_path), lambda m: self.post(self.log, "PREVIEW", m, "dim"))
        except OSError as exc:
            messagebox.showerror("Preview failed", str(exc))
            return
        self.preview_page = url + quote(page)
        self.preview_var.set(self.preview_page)
        self.url_var.set(self.preview_page)
        self.preview_button.configure(text="Stop preview")
        self.open_button.configure(state="normal")
        self.log("PREVIEW", f"Static preview at {self.preview_page} (also set as the load test URL).", "ok")

    def preview_stop(self):
        if self.preview.url:
            self.preview.stop()
            self.preview_var.set("")
            self.preview_button.configure(text="Start static preview")
            self.open_button.configure(state="disabled")
            self.log("PREVIEW", "Preview server stopped.", "dim")

    def open_preview(self):
        if self.preview.url:
            webbrowser.open(self.preview_page)

    # ---------------------------------------------------------------- operations
    def start_load(self):
        if self.busy():
            return
        try:
            url = loadtest.validate_target(self.url_var.get())
            total, concurrency = int(self.requests_var.get()), int(self.concurrency_var.get())
        except ValueError as exc:
            self.log("LOAD_TEST", str(exc), "error")
            messagebox.showerror("Load test", str(exc))
            return
        self.config.last_url = url
        try:
            cfg.save_config(self.config)
        except OSError as exc:
            self.log("CONFIG", f"Could not save settings: {exc}", "warn")
        ramp = self.ramp_var.get()
        self.verdict_var.set("Testing...")
        self.verdict_label.configure(foreground=theme.FG)

        def job(cancel):
            outcome = "ERROR: see console."
            try:
                outcome = loadtest.run_load_test(url, total, concurrency, ramp, cancel,
                                                 lambda m, lv="info": self.post(self.log, "LOAD_TEST", m, lv))
            finally:
                self.post(self._load_done, outcome)

        self._start("Load test", job)

    def _load_done(self, outcome: str):
        color = theme.OK if outcome.startswith("SURVIVED") else \
            theme.WARN if outcome.startswith(("STRAINED", "STOPPED", "INCONCLUSIVE", "NO ")) else theme.ERR
        self.verdict_var.set(outcome)
        self.verdict_label.configure(foreground=color)
        self.log("LOAD_TEST", f"Verdict: {outcome}", "ok" if color == theme.OK else "warn")

    def start_audit(self):
        if self.busy():
            return
        folder, entry, selected = self.project_var.get(), self.entry_var.get(), self.enabled_skills()
        if not folder:
            messagebox.showinfo("Project audit", "Choose a project folder first.")
            return
        if not entry:
            self.choose_entry()
            entry = self.entry_var.get()
            if not entry:
                return
        if not selected:
            messagebox.showinfo("Project audit", "Enable at least one skill.")
            return
        if not self.save_settings(quiet=True):
            return
        provider = self.config.provider
        base_url, model, key = self.config.base_url, self.config.model, self.config.api_key()
        use_ai, registry = self.use_ai_var.get(), self.registry_var.get()
        will_send = use_ai and (key or not cfg.PROVIDERS[provider]["needs_key"])
        if will_send:
            try:
                scan = scanner.scan_project(folder, entry)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Cannot read project", str(exc))
                return
            estimate = auditor.estimate_tokens(
                auditor.make_chunks(scan, cfg.chunk_tokens(provider, base_url)), selected)
            if not messagebox.askokcancel(
                    "Send code for AI review?",
                    f"Source files from this project will be sent to:\n{base_url}\nModel: {model}\n\n"
                    f"About {estimate.total:,} input tokens in {estimate.requests} request(s).\n"
                    ".env files stay on this computer and recognised secrets are masked, "
                    "but masking cannot catch everything."):
                self.log("PROJECT_AUDIT", "Cancelled before sending anything.", "warn")
                return
        elif use_ai:
            if not messagebox.askokcancel("No API key", f"No API key for {provider}.\n"
                                                        "Run the offline pattern checks only?"):
                return
        self.log("PROJECT_AUDIT", f"Selected project: {folder}")

        def job(cancel):
            scan = scanner.scan_project(folder, entry)
            result = auditor.run_audit(scan, entry, selected, provider, base_url, model, key,
                                       lambda m, lv="info": self.post(self.log, "PROJECT_AUDIT", m, lv),
                                       cancel, use_ai=use_ai, check_registry=registry)
            engine = f"{provider} {model}" if result.ai_requests_total else "not used"
            markdown = report.to_markdown(result, folder, scan.project_type, entry, engine)
            try:
                saved = report.save(markdown)
                self.post(self.log, "PROJECT_AUDIT", f"Report saved: {saved}", "ok")
            except OSError as exc:
                self.post(self.log, "PROJECT_AUDIT", f"Could not save report: {exc}", "error")
            self.post(self.show_report, result, markdown)

        self._start("Security audit", job)

    # ---------------------------------------------------------------- report
    def show_report(self, result, markdown: str):
        self.findings, self.report_markdown = result.findings, markdown
        self.tree.delete(*self.tree.get_children())
        for index, f in enumerate(result.findings):
            where = f"{f.file}:{f.line}" if f.line else f.file
            self.tree.insert("", "end", iid=str(index), tags=(f.severity,),
                             values=(f.severity.upper(), where, f.title, f.source))
        summary = f"{len(result.findings)} finding(s)."
        if result.problems:
            summary += " INCOMPLETE: " + " ".join(result.problems)[:300]
        self.summary_var.set(summary)
        self.summary_label.configure(foreground=theme.WARN if result.problems else theme.OK)
        self.export_button.configure(state="normal")
        self.log("PROJECT_AUDIT", summary, "warn" if result.problems or result.findings else "ok")
        if result.findings:
            self.tree.selection_set("0")
        else:
            self._set_detail([("", "No issues detected by the checks that ran. "
                                   "That does not prove the project is secure.")])
        self.tabs.select(2)

    def _set_detail(self, parts):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        for heading, body in parts:
            if heading:
                self.detail.insert("end", heading + "\n", "head")
            self.detail.insert("end", body + "\n")
        self.detail.configure(state="disabled")

    def _show_finding(self, _event=None):
        if self.tree.selection():
            f = self.findings[int(self.tree.selection()[0])]
            self._set_detail([(f"{f.title}  ({f.skill})", f.description), ("How to fix", f.fix)])

    def export_report(self):
        path = filedialog.asksaveasfilename(defaultextension=".md", initialfile="breakpoint-report.md",
                                            filetypes=[("Markdown", "*.md")])
        if path:
            try:
                Path(path).write_text(self.report_markdown, encoding="utf-8")
                self.log("PROJECT_AUDIT", f"Report exported to {path}", "ok")
            except OSError as exc:
                messagebox.showerror("Export failed", str(exc))

    def close(self):
        self.cancel.set()
        self.preview.stop()
        self.root.destroy()
