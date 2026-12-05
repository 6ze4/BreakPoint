# Missing Rate Limiting & Resource Exhaustion

Endpoints that can be abused until the app falls over or the bill explodes.

## Look for
- Login, signup, password reset, OTP, email/SMS and AI-proxy endpoints with no rate limit.
- Unbounded request body or upload sizes; list endpoints with no pagination.
- Outbound calls with no timeout; unbounded loops, caches or queues driven by user input.
- Regular expressions vulnerable to catastrophic backtracking.

## Recommended fix
Add per-IP and per-account rate limits, size limits, pagination and timeouts.
