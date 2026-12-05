"""Protect the API key at rest.

Windows: DPAPI, so only the same Windows user account can decrypt it.
Other systems: XOR with a random per-install key file (owner-only permissions).
The second method is obfuscation, not strong encryption: anyone who can read
both files can recover the key.
"""
import base64
import os
import secrets
import sys

from . import paths


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    source = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    result = Blob()
    func = (ctypes.windll.crypt32.CryptProtectData if protect
            else ctypes.windll.crypt32.CryptUnprotectData)
    if not func(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)):
        raise OSError("Windows DPAPI call failed")
    try:
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(result.pbData)


def _local_key() -> bytes:
    key_file = paths.DATA / ".keyfile"
    if not key_file.exists():
        paths.DATA.mkdir(parents=True, exist_ok=True)
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(secrets.token_bytes(512))
    return key_file.read_bytes()


def _xor(data: bytes) -> bytes:
    key = _local_key()
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def protect(plain: str) -> str:
    if not plain:
        return ""
    if sys.platform == "win32":
        return "dpapi:" + base64.b64encode(_dpapi(plain.encode(), True)).decode()
    return "local:" + base64.b64encode(_xor(plain.encode())).decode()


def reveal(stored: str) -> str:
    if not stored:
        return ""
    try:
        scheme, payload = stored.split(":", 1)
        raw = base64.b64decode(payload)
        if scheme == "dpapi":
            return _dpapi(raw, False).decode()
        if scheme == "local":
            return _xor(raw).decode()
    except (ValueError, OSError):
        pass
    return ""


def mask(plain: str) -> str:
    if not plain:
        return "(none)"
    return f"****{plain[-4:]}" if len(plain) > 8 else "****"
