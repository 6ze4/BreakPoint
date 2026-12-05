"""Skills are Markdown files in /skills. The first '# ' line is the title."""
import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import paths

BUILTIN_IDS = [
    "slopsquatting_check", "secrets_exposure", "access_control", "rate_limit_check",
    "injection_audit", "cors_open_db", "xss_dom_sinks", "path_traversal",
]


@dataclass
class Skill:
    id: str
    title: str
    content: str
    path: Path
    enabled: bool = True


def _disabled() -> set[str]:
    try:
        return set(json.loads(paths.SKILL_STATE_FILE.read_text(encoding="utf-8"))["disabled"])
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def _title(content: str, fallback: str) -> str:
    for line in content.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback.replace("_", " ").title()


def load_skills() -> list[Skill]:
    disabled = _disabled()
    skills = []
    for path in sorted(paths.SKILLS.glob("*.md")):
        content = path.read_text(encoding="utf-8", errors="replace")
        skills.append(Skill(path.stem, _title(content, path.stem), content, path, path.stem not in disabled))
    order = {name: i for i, name in enumerate(BUILTIN_IDS)}
    skills.sort(key=lambda s: (order.get(s.id, len(order)), s.id))
    return skills


def save_enabled(skills: list[Skill]) -> None:
    paths.DATA.mkdir(parents=True, exist_ok=True)
    state = {"disabled": [s.id for s in skills if not s.enabled]}
    paths.SKILL_STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def new_skill_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:50] or "custom_skill"
    candidate, n = slug, 2
    while (paths.SKILLS / f"{candidate}.md").exists():
        candidate, n = f"{slug}_{n}", n + 1
    return candidate


def write_skill(skill_id: str, content: str) -> None:
    paths.SKILLS.mkdir(parents=True, exist_ok=True)
    (paths.SKILLS / f"{skill_id}.md").write_text(content.rstrip() + "\n", encoding="utf-8")


def remove_skill(skill: Skill) -> None:
    skill.path.unlink(missing_ok=True)
