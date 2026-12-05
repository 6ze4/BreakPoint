"""Provider presets and the persisted model configuration."""
import json
import os
from urllib.parse import urlparse

from pydantic import BaseModel, ValidationError, model_validator

from . import paths, secretstore

# base_url is only used to fill an empty Base URL box. chunk_tokens = source code per request.
PROVIDERS = {
    "Anthropic": {"base_url": "https://api.anthropic.com", "needs_key": True, "chunk_tokens": 60000},
    "OpenRouter": {"base_url": "https://openrouter.ai/api/v1", "needs_key": True, "chunk_tokens": 60000},
    "OpenAI": {"base_url": "https://api.openai.com/v1", "needs_key": True, "chunk_tokens": 60000},
    # Any OpenAI-compatible server (Groq, Ollama, LM Studio, a gateway...).
    "Custom": {"base_url": "", "needs_key": False, "chunk_tokens": 20000},
}
DEFAULT_PROVIDER = "Anthropic"
DEFAULT_MODEL = "claude-sonnet-5-5"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
LOCAL_CHUNK_TOKENS = 2500  # local models often have small default context windows


def is_local(url: str) -> bool:
    return urlparse(url.strip()).hostname in LOCAL_HOSTS


def chunk_tokens(provider: str, base_url: str) -> int:
    if provider == "Custom" and is_local(base_url):
        return LOCAL_CHUNK_TOKENS
    return PROVIDERS[provider]["chunk_tokens"]


class AppConfig(BaseModel):
    provider: str = DEFAULT_PROVIDER
    base_url: str = PROVIDERS[DEFAULT_PROVIDER]["base_url"]
    model: str = DEFAULT_MODEL
    api_key_protected: str = ""
    # The server the key was saved for; the key is never loaded for any other one.
    key_origin: str = ""
    last_project: str = ""
    last_url: str = "http://127.0.0.1:3000"

    @model_validator(mode="before")
    @classmethod
    def _upgrade(cls, data):
        """Read config.json written by version 1.0 (one settings block per provider)."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        old = data.pop("providers", None)
        name = data.get("provider", DEFAULT_PROVIDER)
        if isinstance(old, dict) and isinstance(old.get(name), dict):
            data.update(old[name])
        if name not in PROVIDERS:
            data["provider"] = "Custom" if name in ("Groq", "Local Ollama") else DEFAULT_PROVIDER
        return data

    def api_key(self) -> str:
        if self.key_origin != origin(self.base_url):
            return ""
        return secretstore.reveal(self.api_key_protected)

    def set_model_settings(self, provider: str, base_url: str, model: str, api_key: str) -> None:
        self.provider = provider
        self.base_url = base_url.strip().rstrip("/")
        self.model = model.strip()
        self.api_key_protected = secretstore.protect(api_key.strip())
        self.key_origin = origin(self.base_url) if api_key.strip() else ""


def origin(url: str) -> str:
    parsed = urlparse(url.strip())
    return f"{parsed.scheme}://{parsed.netloc}".lower()


def check_base_url(url: str, has_key: bool) -> None:
    """Raise ValueError for URLs that are malformed or would leak a key."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Base URL must look like https://host/path")
    if has_key and parsed.scheme == "http" and parsed.hostname not in LOCAL_HOSTS:
        raise ValueError("Refusing to send an API key over plain http to a remote host. Use https.")


def load_config() -> tuple[AppConfig, str]:
    """Return (config, warning). A broken file is kept as a backup, not overwritten."""
    if not paths.CONFIG_FILE.exists():
        return AppConfig(), ""
    try:
        return AppConfig.model_validate_json(paths.CONFIG_FILE.read_text(encoding="utf-8")), ""
    except (ValidationError, ValueError, OSError) as exc:
        backup = paths.CONFIG_FILE.with_suffix(".json.bak")
        paths.CONFIG_FILE.replace(backup)
        return AppConfig(), f"config.json was unreadable ({type(exc).__name__}); saved as {backup.name}"


def save_config(config: AppConfig) -> None:
    paths.DATA.mkdir(parents=True, exist_ok=True)
    temp = paths.CONFIG_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(config.model_dump(), indent=2), encoding="utf-8")
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    temp.replace(paths.CONFIG_FILE)
