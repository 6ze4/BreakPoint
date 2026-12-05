# Broken Access Control & Auth Gaps

Users reaching data or actions that are not theirs.

## Look for
- Routes that read or change data with no authentication check.
- Object lookups by a client-supplied ID without checking ownership (IDOR).
- Authorization decided in the browser only, or from a client-controlled role field.
- JWTs decoded without verification, `none` algorithm, missing expiry, insecure session cookies, plain or fast-hashed passwords.

## Recommended fix
Enforce authentication and ownership checks on the server for every route; verify tokens; hash passwords with bcrypt, scrypt or Argon2.
