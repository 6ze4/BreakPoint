"""Approximate token counting. Real usage depends on the model's tokenizer."""
import math
from dataclasses import dataclass

CHARS_PER_TOKEN = 3.5


def estimate(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


@dataclass
class TokenEstimate:
    file_tokens: int = 0
    skill_tokens: int = 0
    requests: int = 0

    @property
    def total(self) -> int:
        return self.file_tokens + self.skill_tokens
