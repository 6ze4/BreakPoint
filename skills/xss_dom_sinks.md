# XSS & Unsafe DOM Sinks

Attacker-controlled content executing in another user's browser.

## Look for
- `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` with dynamic data.
- `dangerouslySetInnerHTML`, `v-html`, disabled template auto-escaping (`|safe`).
- User-controlled `href`/`src` values that could be `javascript:` URLs.
- Server responses that echo input into HTML; missing Content-Security-Policy.

## Recommended fix
Use `textContent` or framework escaping; sanitize required HTML with a maintained library such as DOMPurify; add a CSP.
