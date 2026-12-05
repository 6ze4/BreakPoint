# Hardcoded Secrets & Exposed Env

Credentials committed to source or shipped to the client.

## Look for
- API keys, tokens, passwords, private keys or connection strings written in source files.
- Secrets exposed through public env prefixes (`NEXT_PUBLIC_`, `VITE_`, `REACT_APP_`).
- `.env` files not listed in `.gitignore`.
- Secrets printed to logs or returned in API responses; weak default fallbacks such as `SECRET || 'dev'`.

## Recommended fix
Rotate any exposed credential, move it to a server-side environment variable or secret manager, and ignore `.env` in git.
