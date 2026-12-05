# BreakPoint

**Can your app survive?** A local desktop utility for load checks and security audits of your own projects.
Developed by **A&M Team**. Open source (MIT).

No login, no cloud hosting, no proxy keys. You bring your own model API key, or run offline / with Ollama.

## Install

Requires Python 3.10+ with Tkinter.

```
python setup.py          # Windows
python3 setup.py         # macOS / Linux
```

The installer asks where to install, creates `assets/ lib/ code/ skills/ data/`, makes a private `.venv`
with `httpx`, `pydantic` and `anthropic`, writes the icon and a launcher (`BreakPoint.bat` or
`BreakPoint.sh`), adds a desktop shortcut and starts the app. If the chosen folder already has other files,
it installs into a `BreakPoint` subfolder. Reinstalling keeps your settings and skills.

Options: `--dir PATH`, `--no-launch`, `--no-shortcuts`, `--skip-deps`, `--cli`.

Tkinter missing? Ubuntu/Debian: `sudo apt install python3-tk python3-venv`.

## Use

**Project Audit**
1. Choose a project folder, then pick the file in **Select Main Entry Point**.
2. Tick skills. The token card updates before anything is sent.
3. Run the audit. Findings and fixes appear in the **Report** tab; a copy is saved in `data/reports/`.
4. Optional: **Start static preview** serves the folder on `127.0.0.1` (static files only).

BreakPoint reads your project; it never executes it or changes it. To load-test a Node, Python or other
server app, start it yourself first.

**Load & Resilience** sends GET requests to `localhost`, `127.0.0.1` or `[::1]` only
(max 5000 requests, concurrency 100), optionally ramping up to find the breaking point.

| Verdict | Meaning |
|---|---|
| SURVIVED | no 5xx or connection errors, p95 at most 2 s |
| STRAINED | up to 5% failures, or p95 above 2 s |
| BROKE | more than 5% failures, or no answer afterwards |
| INCONCLUSIVE | every response was 401/403/404/405 |

## Model configuration

| Provider | Fills an empty Base URL with | API format |
|---|---|---|
| **Anthropic** (default) | `https://api.anthropic.com` | Anthropic |
| OpenRouter | `https://openrouter.ai/api/v1` | OpenAI-compatible |
| OpenAI | `https://api.openai.com/v1` | OpenAI-compatible |
| Custom | nothing | OpenAI-compatible |

- Selecting a provider never overwrites a Base URL, key or model already in the form. To get a provider's
  default URL, clear Base URL and select the provider again.
- **Model** is free text: type or paste the exact ID your provider expects.
- Use **Custom** for Groq (`https://api.groq.com/openai/v1`) or Ollama (`http://localhost:11434/v1`).
- Fields support Ctrl+V / C / X / A (Cmd on macOS), a right-click menu, and Paste buttons.

## Skills

Markdown files in `skills/`. Eight are preinstalled: slopsquatting, secrets, access control, rate limiting,
injection, CORS/open storage, XSS and path traversal. Add, edit, remove or toggle them in the app.
All selected skills are reviewed together in each API request, to avoid paying for your code once per skill.
Custom skills are used by the AI review only; offline checks cover the built-in topics.

## Privacy and security

- With AI review on, source code goes to the provider at your Base URL, after a confirmation.
- `.env` files are never uploaded. Recognised secret formats are masked first; **masking is not exhaustive**.
- Package verification (off by default) sends package names to npm / PyPI.
- API keys are stored in `data/config.json`: encrypted with DPAPI on Windows; on macOS/Linux only
  obfuscated with a local key file and owner-only permissions. A key is tied to the server it was saved for.

## Limits

Findings are leads to verify, not proof. Offline checks are pattern matching; AI review can miss issues or
invent them. Token counts are approximations (about 3.5 characters per token) and exclude output tokens.
Files over 200 KB, more than 400 files, dependency folders and lock files are skipped; the console lists them.
Only test systems and code you are allowed to test.

## Layout

```
setup.py   installer (icon embedded)
code/      Tkinter app (main.py, bp_*.py)
lib/       core logic, no UI
skills/    audit skills
assets/    icons
data/      config.json, reports (created at runtime)
tests/     python -m unittest discover tests
```

## Credits

Created by **A&M Team**.
