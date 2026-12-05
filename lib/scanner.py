"""Read a project folder safely: read-only, size-capped, no symlinks."""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "venv", ".venv", "env", "__pycache__", "dist",
             "build", "out", ".next", ".nuxt", "target", "vendor", "coverage", ".idea", ".vscode",
             ".cache", ".turbo", ".svelte-kit", "Pods", ".gradle", "bin", "obj"}
TEXT_EXTS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".py", ".go", ".rb", ".php", ".java",
             ".kt", ".cs", ".rs", ".swift", ".c", ".cpp", ".h", ".html", ".htm", ".vue", ".svelte",
             ".astro", ".sql", ".rules", ".json", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".sh",
             ".prisma", ".graphql", ".tf", ".xml", ".txt"}
SPECIAL_NAMES = {"Dockerfile", "Makefile", "Procfile", "go.mod", "Gemfile", ".gitignore"}
LOCK_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock",
              "composer.lock", "Cargo.lock", "go.sum"}
MANIFESTS = ("package.json", "requirements.txt", "pyproject.toml", "go.mod", "Cargo.toml",
             "composer.json", "Gemfile", "pom.xml", "Pipfile")
ENTRY_CANDIDATES = ["index.js", "server.js", "app.js", "main.js", "index.ts", "server.ts", "app.ts",
                    "main.ts", "app.py", "main.py", "manage.py", "server.py", "wsgi.py", "main.go",
                    "index.php", "index.html", "main.rs", "config.ru", "Program.cs"]
MAX_FILE_BYTES = 200_000
MAX_FILES = 400


@dataclass
class SourceFile:
    rel: str
    text: str

    @property
    def is_env(self) -> bool:
        name = Path(self.rel).name.lower()
        return (name == ".env" or name.startswith(".env.") or name.endswith(".env"))


@dataclass
class ScanResult:
    root: Path
    project_type: str
    files: list[SourceFile] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)


def is_env_name(name: str) -> bool:
    return SourceFile(name, "").is_env


def root_files(root: Path) -> list[str]:
    """Files in the project root, likely entry points first."""
    names = [p.name for p in root.iterdir()
             if p.is_file() and not p.is_symlink() and not p.name.startswith(".")]
    rank = {n: i for i, n in enumerate(ENTRY_CANDIDATES)}

    def key(name: str):
        if name in rank:
            return (0, rank[name], name)
        code = Path(name).suffix in TEXT_EXTS - {".json", ".txt", ".toml", ".yml", ".yaml", ".xml", ".ini", ".cfg"}
        return (1 if code else 2, 0, name.lower())

    return sorted(names, key=key)


def detect_type(root: Path) -> str:
    has = lambda name: (root / name).is_file()
    if has("package.json"):
        try:
            data = json.loads((root / "package.json").read_text(encoding="utf-8", errors="replace"))
            deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        except (ValueError, OSError, AttributeError, TypeError):
            deps = {}
        for dep, label in (("next", "Next.js"), ("nuxt", "Nuxt"), ("react", "React"), ("vue", "Vue"),
                           ("svelte", "Svelte"), ("express", "Express")):
            if dep in deps:
                return f"Node.js ({label})"
        return "Node.js"
    if has("requirements.txt") or has("pyproject.toml") or has("Pipfile") or any(root.glob("*.py")):
        return "Python"
    for name, label in (("go.mod", "Go"), ("Cargo.toml", "Rust"), ("composer.json", "PHP"),
                        ("Gemfile", "Ruby"), ("pom.xml", "Java"), ("index.html", "Static website")):
        if has(name):
            return label
    return "Unknown"


def scan_project(root: str | Path, entry_point: str = "") -> ScanResult:
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"Not a folder: {root}")
    found: list[Path] = []
    skipped: list[tuple[str, str]] = []
    for folder, dirs, names in os.walk(root, followlinks=False):
        for d in sorted(dirs):
            if d in SKIP_DIRS:
                skipped.append((Path(folder, d).relative_to(root).as_posix() + "/", "dependency/build folder"))
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not Path(folder, d).is_symlink())
        for name in sorted(names):
            path = Path(folder, name)
            rel = path.relative_to(root).as_posix()
            if path.is_symlink() or not path.is_file():
                skipped.append((rel, "symlink or special file"))
            elif name in LOCK_FILES:
                skipped.append((rel, "lock file"))
            elif path.suffix.lower() in TEXT_EXTS or name in SPECIAL_NAMES or is_env_name(name):
                found.append(path)

    def priority(path: Path):
        rel = path.relative_to(root).as_posix()
        if rel == entry_point:
            return (0, rel)
        if rel in MANIFESTS:
            return (1, rel)
        if is_env_name(path.name) or rel == ".gitignore":
            return (2, rel)
        data_like = path.suffix.lower() in {".json", ".txt", ".xml", ".yml", ".yaml"}
        return (4 if data_like else 3, rel)

    result = ScanResult(root=root, project_type=detect_type(root), skipped=skipped)
    for path in sorted(found, key=priority):
        rel = path.relative_to(root).as_posix()
        if len(result.files) >= MAX_FILES:
            result.skipped.append((rel, f"over the {MAX_FILES}-file limit"))
            continue
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                result.skipped.append((rel, "larger than 200 KB"))
                continue
            raw = path.read_bytes()
        except OSError as exc:
            result.skipped.append((rel, f"unreadable: {exc.strerror}"))
            continue
        if b"\x00" in raw[:4096]:
            result.skipped.append((rel, "binary"))
            continue
        result.files.append(SourceFile(rel, raw.decode("utf-8", errors="replace")))
    return result
