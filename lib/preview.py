"""Loopback-only static preview server. Serves files; never runs project code."""
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse


class _Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, log=None, **kwargs):
        self._log = log
        super().__init__(*args, **kwargs)

    def send_head(self):
        port = self.server.server_address[1]
        # Reject other Host names (protects against DNS rebinding).
        if self.headers.get("Host", "") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.send_error(403)
            return None
        root = Path(self.directory).resolve()
        target = Path(self.translate_path(self.path)).resolve()
        hidden = any(part.startswith(".") for part in unquote(urlparse(self.path).path).split("/") if part)
        if hidden or not target.is_relative_to(root) or target.name.lower().endswith(".env"):
            self.send_error(404)
            return None
        if target.is_dir():
            index = target / "index.html"
            if index.is_symlink() and not index.resolve().is_relative_to(root):
                self.send_error(404)
                return None
        return super().send_head()

    def list_directory(self, path):
        self.send_error(404, "No index.html in this folder")
        return None

    def log_message(self, fmt, *args):
        if self._log:
            self._log(fmt % args)


class PreviewServer:
    def __init__(self):
        self._server = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}/" if self._server else ""

    def start(self, folder: str, log=None) -> str:
        self.stop()
        handler = partial(_Handler, directory=str(folder), log=log)
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self.url

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
