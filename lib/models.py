"""Shared data models."""
from pydantic import BaseModel, field_validator

SEVERITIES = ["critical", "high", "medium", "low", "info"]


class Finding(BaseModel):
    skill: str = "general"
    severity: str = "medium"
    file: str = ""
    line: int = 0
    title: str
    description: str = ""
    fix: str = ""
    source: str = "ai"

    @field_validator("severity", mode="before")
    @classmethod
    def _severity(cls, value):
        value = str(value).lower()
        return value if value in SEVERITIES else "medium"

    @field_validator("line", mode="before")
    @classmethod
    def _line(cls, value):
        try:
            return max(0, int(str(value).split("-")[0]))
        except ValueError:
            return 0

    @field_validator("skill", "file", "title", "description", "fix", mode="before")
    @classmethod
    def _text(cls, value):
        return "" if value is None else str(value)
