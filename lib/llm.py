"""One request/response call: Anthropic SDK, or OpenAI-compatible HTTP for the rest."""
from dataclasses import dataclass

import anthropic
import httpx

from .config import PROVIDERS, check_base_url, is_local

MAX_OUTPUT_TOKENS = 16000


class LLMError(Exception):
    pass


@dataclass
class LLMReply:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    truncated: bool = False


def complete(provider: str, base_url: str, model: str, api_key: str, system: str, user: str) -> LLMReply:
    try:
        check_base_url(base_url, bool(api_key))
    except ValueError as exc:
        raise LLMError(str(exc)) from exc
    if PROVIDERS[provider]["needs_key"] and not api_key:
        raise LLMError(f"No API key set for {provider}.")
    if not model:
        raise LLMError("No model ID set.")
    if provider == "Anthropic":
        return _anthropic(base_url, model, api_key, system, user)
    return _openai_compatible(provider, base_url, model, api_key, system, user)


def _anthropic(base_url, model, api_key, system, user) -> LLMReply:
    base = base_url.rstrip("/").removesuffix("/v1")  # the SDK adds /v1 itself
    try:
        with anthropic.Anthropic(api_key=api_key, base_url=base, max_retries=2, timeout=600) as client:
            with client.messages.stream(model=model, max_tokens=MAX_OUTPUT_TOKENS, system=system,
                                        messages=[{"role": "user", "content": user}]) as stream:
                message = stream.get_final_message()
    except anthropic.APIStatusError as exc:
        raise LLMError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
    except anthropic.APIError as exc:
        raise LLMError(f"Anthropic request failed: {exc}") from exc
    except Exception as exc:  # e.g. the connection dropping mid-stream
        raise LLMError(f"Anthropic request failed: {type(exc).__name__}: {exc}") from exc
    if message.stop_reason == "refusal":
        raise LLMError("The model declined this request (stop_reason=refusal).")
    text = "".join(block.text for block in message.content if block.type == "text")
    return LLMReply(text, message.usage.input_tokens, message.usage.output_tokens,
                    message.stop_reason == "max_tokens")


def _openai_compatible(provider, base_url, model, api_key, system, user) -> LLMReply:
    body = {"model": model, "messages": [{"role": "system", "content": system},
                                         {"role": "user", "content": user}]}
    if provider == "OpenAI":
        body["max_completion_tokens"] = MAX_OUTPUT_TOKENS
    else:
        body["max_tokens"] = 2000 if provider == "Custom" and is_local(base_url) else MAX_OUTPUT_TOKENS
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        response = httpx.post(f"{base_url.rstrip('/')}/chat/completions", json=body,
                              headers=headers, timeout=600)
        if response.status_code >= 400:
            raise LLMError(f"{provider} API error {response.status_code}: {response.text[:300]}")
        data = response.json()
        choice = data["choices"][0]
        usage = data.get("usage") or {}
        return LLMReply(choice["message"].get("content") or "", usage.get("prompt_tokens", 0),
                        usage.get("completion_tokens", 0), choice.get("finish_reason") == "length")
    except httpx.HTTPError as exc:
        raise LLMError(f"Network error: {exc}") from exc
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise LLMError(f"Unexpected response from {provider}: {type(exc).__name__}") from exc
