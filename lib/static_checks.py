"""Offline pattern checks. They are heuristics: expect misses and false positives."""
import json
import re
from pathlib import Path
from urllib.parse import quote

from .models import Finding
from .scanner import ScanResult, SourceFile

SECRET_PATTERNS = [
    ("Anthropic API key", r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    ("OpenRouter API key", r"sk-or-[A-Za-z0-9_\-]{20,}"),
    ("OpenAI-style API key", r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{20,}"),
    ("Groq API key", r"\bgsk_[A-Za-z0-9]{20,}"),
    ("AWS access key ID", r"\bAKIA[0-9A-Z]{16}\b"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("Google API key", r"\bAIza[0-9A-Za-z_\-]{35}"),
    ("Stripe live key", r"\b[sr]k_live_[A-Za-z0-9]{16,}"),
    ("Slack token", r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    ("Private key", r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----(?:[\s\S]*?-----END (?:[A-Z ]+ )?PRIVATE KEY-----)?"),
    ("JSON Web Token", r"\beyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
]
# Group 2 is the secret value.
ASSIGNMENT = re.compile(
    r"""(?i)((?:api[_-]?key|secret|token|passw(?:or)?d|passwd|private[_-]?key|access[_-]?key)[\w-]*["']?\s*[:=]\s*["'])"""
    r"""([^"'\n]{8,})(?=["'])""")
URL_CREDENTIALS = re.compile(r"\b([a-z][a-z0-9+.\-]*://[^\s:/@'\"]+:)([^\s@/'\"]{3,})(?=@)")
# Unquoted values in config files: `DB_PASSWORD: abc123...` / `export API_TOKEN=...`
BARE_ASSIGNMENT = re.compile(
    r"""(?im)^(\s*(?:-\s+|export\s+|ENV\s+)?[\w.\-]*(?:api[_-]?key|secret|token|passw(?:or)?d|passwd|private[_-]?key|access[_-]?key)"""
    r"""[\w\-]*(?:\s*[:=]\s*|[ \t]+))([^\s"'#(){}\[\],;]{8,})[ \t]*$""")
CONFIG_SUFFIXES = {".yml", ".yaml", ".ini", ".cfg", ".toml", ".sh", ".txt", ".tf"}


def is_config(rel: str) -> bool:
    path = Path(rel)
    return path.suffix.lower() in CONFIG_SUFFIXES or path.name in ("Dockerfile", "Procfile", "Makefile")


PLACEHOLDER = re.compile(r"(?i)^(your|example|changeme|change_me|xxx|\*\*\*|<|\$\{|\{\{|process\.env|todo|placeholder)")

# (skill, severity, title, regex, fix)
RULES = [
    ("injection_audit", "high", "SQL built from dynamic strings",
     r"""(?i)(?:f["'](?:select|insert|update|delete)\b[^"'\n]*\{|`\s*(?:select|insert|update|delete)\b[^`\n]*\$\{|["']\s*(?:select|insert into|update|delete from)\b[^"'\n]*(?:["']\s*\+|%s["']\s*%\s))""",
     "Use parameterized queries."),
    ("injection_audit", "high", "Shell command execution",
     r"\bos\.system\s*\(|shell\s*=\s*True|\bexecSync\s*\(\s*[`'\"][^)\n]*(?:\$\{|\+)|\bexec\s*\(\s*`[^`]*\$\{",
     "Pass an argument list without a shell and validate input."),
    ("injection_audit", "high", "Dynamic code evaluation",
     r"(?<![\w.])eval\s*\(|new\s+Function\s*\(|\bpickle\.loads?\s*\(|\byaml\.load\s*\((?![^)\n]*SafeLoader)",
     "Do not evaluate or deserialize untrusted data."),
    ("xss_dom_sinks", "medium", "Unsafe DOM sink",
     r"""\.(?:inner|outer)HTML\s*\+?=(?!\s*(?:["'][^"'$+]*["']\s*;?\s*$))|dangerouslySetInnerHTML|\bv-html\s*=|document\.write(?:ln)?\s*\(|insertAdjacentHTML\s*\(|\|\s*safe\s*\}\}""",
     "Use textContent or framework escaping; sanitize any required HTML."),
    ("cors_open_db", "medium", "CORS allows any origin",
     r"""Access-Control-Allow-Origin["']?\s*[,:]\s*["']\*|\bcors\(\s*\)|origin\s*:\s*(?:["']\*["']|true\b)|allow_origins\s*=\s*\[\s*["']\*["']|CORS_ORIGIN_ALLOW_ALL\s*=\s*True|CORS_ALLOW_ALL_ORIGINS\s*=\s*True""",
     "Allow-list the exact origins you need."),
    ("cors_open_db", "critical", "Database/storage rules open to everyone",
     r"""allow\s+(?:read|write)[\w\s,]*:\s*if\s+true|["']\.(?:read|write)["']\s*:\s*(?:true|["']true["'])""",
     "Require authentication and ownership in the rules."),
    ("path_traversal", "high", "File path built from request input",
     r"""(?:\bopen|readFile(?:Sync)?|writeFile(?:Sync)?|createReadStream|sendFile|send_file)\s*\([^)\n]*(?:\breq\.(?:params|query|body)|\brequest\.(?:args|form|values|GET|POST))""",
     "Resolve the path and verify it stays inside an allowed folder."),
    ("access_control", "critical", "Token verification disabled or weak",
     r"""verify\s*=\s*False.{0,60}jwt|jwt\.decode\([^)\n]*verify[\w_]*["']?\s*[:=]\s*False|algorithms?\s*[:=]\s*\[?\s*["']none["']|ignoreExpiration\s*:\s*true""",
     "Always verify signature, algorithm and expiry."),
]
COMPILED = [(s, sev, t, re.compile(p), f) for s, sev, t, p, f in RULES]


def redact(text: str, rel: str = "") -> str:
    """Mask recognised secrets, keeping line numbers unchanged."""
    def hidden(match_text: str) -> str:
        return "[REDACTED_SECRET]" + "\n" * match_text.count("\n")

    for _, pattern in SECRET_PATTERNS:
        text = re.sub(pattern, lambda m: hidden(m.group(0)), text)
    patterns = [ASSIGNMENT] + ([BARE_ASSIGNMENT] if is_config(rel) else [])
    for pattern in patterns:
        text = pattern.sub(lambda m: m.group(0) if PLACEHOLDER.match(m.group(2))
                           else m.group(1) + "[REDACTED_SECRET]", text)
    return URL_CREDENTIALS.sub(r"\1[REDACTED_SECRET]", text)


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _secrets(source: SourceFile) -> list[Finding]:
    findings, seen = [], set()

    def add(label, pos, severity="critical"):
        line = _line_of(source.text, pos)
        if line in seen:
            return
        seen.add(line)
        findings.append(Finding(
            skill="secrets_exposure", severity="medium" if source.is_env else severity,
            file=source.rel, line=line, source="static", title=label,
            description="A credential-like value is stored here (value hidden)."
                        + (" It is in an env file: make sure it is never committed or served." if source.is_env else ""),
            fix="Rotate it if it was ever shared, and load it from a server-side secret store."))

    for label, pattern in SECRET_PATTERNS:
        for match in re.finditer(pattern, source.text):
            add(label, match.start())
    bare = BARE_ASSIGNMENT.finditer(source.text) if is_config(source.rel) or source.is_env else ()
    for match in [*ASSIGNMENT.finditer(source.text), *bare]:
        if not PLACEHOLDER.match(match.group(2)):
            add("Hardcoded password/secret", match.start(), "high")
    for match in URL_CREDENTIALS.finditer(source.text):
        add("Password inside a connection URL", match.start(), "high")
    return findings


def _gitignore_covers_env(scan: ScanResult) -> bool:
    for f in scan.files:
        if f.rel == ".gitignore":
            return any(line.strip().lstrip("/") in (".env", ".env*", "*.env", ".env.*", "**/.env")
                       for line in f.text.splitlines())
    return False


def dependencies(scan: ScanResult) -> list[tuple[str, str, str, int]]:
    """(ecosystem, name, manifest, line) for registry-installable dependencies."""
    found = []
    for f in scan.files:
        name = Path(f.rel).name
        if name == "package.json":
            try:
                data = json.loads(f.text)
                items = [(k, str(v)) for section in ("dependencies", "devDependencies")
                         for k, v in data.get(section, {}).items()]
            except (ValueError, AttributeError, TypeError):
                continue
            for dep, version in items:
                if version.startswith(("file:", "link:", "workspace:", "git", "http", "npm:")):
                    continue
                pos = f.text.find(f'"{dep}"')
                found.append(("npm", dep, f.rel, _line_of(f.text, pos) if pos >= 0 else 0))
        elif name.startswith("requirements") and name.endswith(".txt"):
            for number, line in enumerate(f.text.splitlines(), 1):
                match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._\-]*)\s*(?:\[[^\]]*\])?\s*(?:[<>=!~;#]|$)", line)
                if match:
                    found.append(("PyPI", match.group(1), f.rel, number))
    return found


def verify_packages(scan: ScanResult, log, cancel, client=None) -> tuple[list[Finding], int]:
    """Ask the public registry whether each name exists. Sends package names only."""
    import httpx

    deps = dependencies(scan)
    findings, unchecked = [], max(0, len(deps) - 150)
    own = client is None
    client = client or httpx.Client(timeout=10, follow_redirects=True)
    try:
        for ecosystem, name, manifest, line in deps[:150]:
            if cancel.is_set():
                break
            url = (f"https://registry.npmjs.org/{quote(name, safe='@')}" if ecosystem == "npm"
                   else f"https://pypi.org/simple/{quote(name.lower().replace('_', '-').replace('.', '-'))}/")
            try:
                status = client.head(url).status_code
            except httpx.HTTPError:
                unchecked += 1
                continue
            if status == 404:
                findings.append(Finding(
                    skill="slopsquatting_check", severity="high", file=manifest, line=line, source="registry",
                    title=f"Package '{name}' does not exist on public {ecosystem}",
                    description="It may be hallucinated, misspelled, or private. An attacker could register this name.",
                    fix="Remove it or correct the name. For private packages, pin them to your private registry."))
                log(f"Package not found on {ecosystem}: {name}")
            elif status >= 400:
                unchecked += 1
    finally:
        if own:
            client.close()
    return findings, unchecked


def run_static_checks(scan: ScanResult, skill_ids: set[str]) -> list[Finding]:
    findings: list[Finding] = []
    for f in scan.files:
        if "secrets_exposure" in skill_ids:
            findings += _secrets(f)
        suffix = Path(f.rel).suffix.lower()
        if suffix in {".txt", ".md"} or f.is_env:
            continue
        lines = f.text.splitlines()
        for number, line in enumerate(lines, 1):
            if len(line) > 600 or line.lstrip().startswith(("//", "#", "*", "<!--")):
                continue
            for skill, severity, title, pattern, fix in COMPILED:
                if skill in skill_ids and pattern.search(line):
                    findings.append(Finding(
                        skill=skill, severity=severity, file=f.rel, line=number, title=title, fix=fix,
                        description="Pattern match: " + redact(line.strip())[:160], source="static"))
    env_files = [f for f in scan.files if f.is_env and not f.rel.endswith((".example", ".sample", ".template"))]
    if "secrets_exposure" in skill_ids and env_files and not _gitignore_covers_env(scan):
        findings.append(Finding(
            skill="secrets_exposure", severity="high", file=env_files[0].rel, source="static",
            title="Env file is not covered by .gitignore", fix="Add `.env*` to .gitignore.",
            description="No root .gitignore rule for .env was found."))
    if "rate_limit_check" in skill_ids:
        code = [f for f in scan.files if Path(f.rel).suffix.lower() in {".js", ".ts", ".py"}]
        limiter = re.compile(r"(?i)rate.?limit|throttl|slowapi|flask.limiter|express-brute")
        auth = re.compile(r"""(?i)(?:\.post|route|\.api_route)\s*\(\s*["'][^"']*(?:login|signin|signup|register|reset|otp)""")
        if not any(limiter.search(f.text) for f in scan.files):
            for f in code:
                match = auth.search(f.text)
                if match:
                    findings.append(Finding(
                        skill="rate_limit_check", severity="medium", file=f.rel,
                        line=_line_of(f.text, match.start()), source="static",
                        title="Authentication route with no visible rate limiting",
                        description="No rate-limit library or code was seen anywhere in the project.",
                        fix="Add per-IP and per-account limits (it may already exist at a proxy or gateway)."))
    return findings
