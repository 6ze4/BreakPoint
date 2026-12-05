# Path Traversal & Backend File Access

Requests escaping the intended folder to read or write server files.

## Look for
- File paths built from request parameters (`open`, `readFile`, `sendFile`, `send_file`).
- Missing check that the resolved path stays inside the base directory.
- Uploads saved under the client's original filename; archive extraction without path checks.
- Static servers exposing the project root, `.git` or `.env`.

## Recommended fix
Resolve the path and verify it is inside an allowed base directory; generate server-side filenames.
