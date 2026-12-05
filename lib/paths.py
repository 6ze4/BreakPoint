"""Locations of the application folders, relative to the install root."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SKILLS = ROOT / "skills"
DATA = ROOT / "data"
REPORTS = DATA / "reports"
CONFIG_FILE = DATA / "config.json"
SKILL_STATE_FILE = DATA / "skills_state.json"
