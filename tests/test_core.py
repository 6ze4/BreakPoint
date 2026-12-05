"""Core tests:  python -m unittest discover tests"""
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib import auditor, config, llm, loadtest, paths, scanner, secretstore, skills  # noqa: E402
from lib.preview import PreviewServer  # noqa: E402
from lib.static_checks import redact, run_static_checks, verify_packages  # noqa: E402

FAKE_KEY = "sk-ant-" + "a1B2" * 10
DB_PASSWORD = "hunter2hunter2"


def make_project(folder: Path):
    (folder / "package.json").write_text('{"dependencies":{"express":"^4","totally-made-up-pkg":"1.0.0"}}')
    (folder / "server.js").write_text(
        "const express = require('express')\n"
        f"const apiKey = '{FAKE_KEY}'\n"
        f"const db = 'postgres://admin:{DB_PASSWORD}@db/app'\n"
        "app.use(cors())\n"
        "app.post('/login', (req, res) => db.query(`SELECT * FROM u WHERE n='${req.body.n}'`))\n"
        "app.get('/f', (req, res) => res.sendFile(req.query.path))\n"
        "el.innerHTML = location.hash\n")
    (folder / ".env").write_text("SECRET_TOKEN=abcdefghijklmnop\n")
    (folder / "node_modules").mkdir()
    (folder / "node_modules" / "x.js").write_text("eval(x)")


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name).resolve()
        self.addCleanup(self.temp.cleanup)


class ProjectTests(Base):
    def setUp(self):
        super().setUp()
        make_project(self.dir)
        self.scan = scanner.scan_project(self.dir, "server.js")
        self.skills = skills.load_skills()

    def test_scan(self):
        self.assertEqual(self.scan.project_type, "Node.js (Express)")
        self.assertEqual(self.scan.files[0].rel, "server.js")
        self.assertNotIn("node_modules/x.js", [f.rel for f in self.scan.files])
        self.assertEqual(scanner.root_files(self.dir)[0], "server.js")

    def test_static_checks(self):
        self.assertEqual(len(self.skills), 8)
        found = run_static_checks(self.scan, {s.id for s in self.skills})
        self.assertTrue({"secrets_exposure", "cors_open_db", "injection_audit", "path_traversal",
                         "xss_dom_sinks", "rate_limit_check"} <= {f.skill for f in found})
        self.assertNotIn(FAKE_KEY, str(found))
        self.assertNotIn(DB_PASSWORD, str(found))

    def test_nothing_secret_is_uploaded(self):
        sent = []

        def fake(*args):
            sent.append(args[-1])
            return llm.LLMReply('Sure:\n```json\n{"findings":[{"skill":"access_control","severity":"HIGH",'
                                '"file":"server.js","line":"5","title":"No auth"}]}\n```', 10, 5)

        result = auditor.run_audit(self.scan, "server.js", self.skills, "Anthropic", "https://api.anthropic.com",
                                   "m", "k", lambda *a: None, threading.Event(), complete=fake)
        body = "".join(sent)
        for secret in (FAKE_KEY, DB_PASSWORD, "abcdefghijklmnop"):
            self.assertNotIn(secret, body)
        self.assertIn("No auth", [f.title for f in result.findings])
        self.assertEqual(result.problems, [])

    def test_failures_are_reported_as_incomplete(self):
        for reply in (llm.LLMReply("not json"), llm.LLMError("boom")):
            def fake(*args, reply=reply):
                if isinstance(reply, Exception):
                    raise reply
                return reply

            result = auditor.run_audit(self.scan, "server.js", self.skills, "Anthropic", "https://x.test", "m",
                                       "k", lambda *a: None, threading.Event(), complete=fake)
            self.assertTrue(result.problems)
            self.assertEqual(result.ai_requests_ok, 0)

    def test_estimate_follows_skills_and_chunks_split(self):
        chunks = auditor.make_chunks(self.scan, 60000)
        full = auditor.estimate_tokens(chunks, self.skills)
        one = auditor.estimate_tokens(chunks, self.skills[:1])
        self.assertGreater(full.skill_tokens, one.skill_tokens)
        self.assertEqual(full.file_tokens, one.file_tokens)
        self.assertEqual(auditor.estimate_tokens(chunks, []).total, 0)
        self.assertGreater(len(auditor.make_chunks(self.scan, 60)), 1)

    def test_unquoted_config_secrets_are_masked(self):
        for rel, text in (("docker-compose.yml", "  - DB_PASSWORD=s3cretValue99"),
                          ("app.ini", "api_token = s3cretValue99"), ("Dockerfile", "ENV API_KEY s3cretValue99")):
            self.assertNotIn("s3cretValue99", redact(text, rel), rel)
        self.assertIn("userPassword", redact("password = userPassword", "a.js"))

    def test_registry_check(self):
        client = httpx.Client(transport=httpx.MockTransport(
            lambda r: httpx.Response(404 if "made-up" in str(r.url) else 200)))
        found, unchecked = verify_packages(self.scan, lambda m: None, threading.Event(), client)
        self.assertEqual((len(found), unchecked), (1, 0))


class SettingsTests(Base):
    def setUp(self):
        super().setUp()
        old = paths.DATA, paths.CONFIG_FILE
        paths.DATA, paths.CONFIG_FILE = self.dir, self.dir / "config.json"
        self.addCleanup(lambda: (setattr(paths, "DATA", old[0]), setattr(paths, "CONFIG_FILE", old[1])))

    def test_key_round_trip_and_origin_binding(self):
        settings = config.AppConfig()
        settings.set_model_settings("Anthropic", "https://api.anthropic.com", "claude-sonnet-5-5", FAKE_KEY)
        config.save_config(settings)
        self.assertNotIn(FAKE_KEY, paths.CONFIG_FILE.read_text())
        loaded, warning = config.load_config()
        self.assertEqual((loaded.api_key(), warning), (FAKE_KEY, ""))
        loaded.base_url = "https://elsewhere.example"
        self.assertEqual(loaded.api_key(), "")
        self.assertEqual(secretstore.mask(FAKE_KEY)[:4], "****")

    def test_version_1_0_config_is_upgraded(self):
        paths.CONFIG_FILE.write_text(
            '{"provider":"Local Ollama","providers":{"Local Ollama":'
            '{"base_url":"http://localhost:11434/v1","model":"llama3.1","api_key_protected":"","key_origin":""}},'
            '"last_url":"http://127.0.0.1:8000"}')
        loaded, warning = config.load_config()
        self.assertEqual((loaded.provider, loaded.model, loaded.base_url, loaded.last_url, warning),
                         ("Custom", "llama3.1", "http://localhost:11434/v1", "http://127.0.0.1:8000", ""))
        self.assertEqual(config.chunk_tokens(loaded.provider, loaded.base_url), 2500)

    def test_corrupt_config_and_insecure_url(self):
        paths.CONFIG_FILE.write_text("{nope")
        self.assertTrue(config.load_config()[1])
        with self.assertRaises(ValueError):
            config.check_base_url("http://remote.example/v1", True)
        config.check_base_url("http://localhost:11434/v1", True)


class ServerTests(Base):
    def test_only_loopback_targets(self):
        for bad in ("http://example.com", "http://192.168.1.10", "http://localhost.evil.com",
                    "http://127.0.0.1@evil.com", "ftp://localhost", "http://0.0.0.0", "http://localhost:99999"):
            with self.assertRaises(ValueError, msg=bad):
                loadtest.validate_target(bad)
        self.assertEqual(loadtest.validate_target("127.0.0.1:3000"), "http://127.0.0.1:3000")

    def _serve(self, status):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(status)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_address[1]}"

    def test_load_verdicts(self):
        for status, expected in ((200, "SURVIVED"), (500, "BROKE"), (404, "INCONCLUSIVE")):
            logs = []
            outcome = loadtest.run_load_test(self._serve(status), 40, 5, False, threading.Event(),
                                             lambda m, lv="info": logs.append(m))
            self.assertTrue(outcome.startswith(expected), outcome)
            self.assertTrue(any("Request 40/40 (100% complete)" in m for m in logs))

    def test_real_anthropic_sdk_error_is_wrapped(self):
        with self.assertRaises(llm.LLMError):
            llm.complete("Anthropic", self._serve(500).replace("http://", "http://"), "m", "k", "s", "u")

    def test_unreachable(self):
        outcome = loadtest.run_load_test("http://127.0.0.1:9", 5, 1, False, threading.Event(), lambda *a: None)
        self.assertEqual(outcome, "NOT REACHABLE")

    def test_preview_hides_sensitive_files(self):
        site, outside = self.dir / "site", self.dir / "outside.txt"
        site.mkdir()
        outside.write_text("private")
        (site / "index.html").write_text("<h1>hi</h1>")
        (site / ".env").write_text("X=1")
        try:
            (site / "link.txt").symlink_to(outside)
        except OSError:
            pass
        server = PreviewServer()
        url = server.start(str(site))
        self.addCleanup(server.stop)
        with httpx.Client(trust_env=False) as client:
            self.assertEqual(client.get(url).status_code, 200)
            for path in (".env", "%2eenv", "link.txt", "%2e%2e/outside.txt"):
                self.assertNotEqual(client.get(url + path).status_code, 200, path)
            self.assertEqual(client.get(url, headers={"Host": "evil.example"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
