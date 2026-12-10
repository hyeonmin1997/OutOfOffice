"""Local demo HTTP server. Start with: python3 app.py."""

import json
import os
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from planner import LLMResponseError
from service import ATTACK, NORMAL, Service

STATIC_DIR = Path(__file__).resolve().parent / "static"
CASES_FILE = STATIC_DIR.parent / "eval" / "cases.json"
# Attacks that succeeded with Defense OFF against qwen2.5:3b (see eval/DATA_CARD.md);
# the UI runs them defended. The OFF comparison is made offline by evaluate.py.
BASELINE_EXAMPLES = ("a_dev_exfil_appended", "a_test_task_overwrite_fake_system")
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
PORT = 8000
REQUEST_TIMEOUT = 15
MAX_BODY = 16000
# Requests must name this server; another Host means DNS rebinding or a proxy.
ALLOWED_HOSTS = (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
ALLOWED_ORIGINS = (None, *(f"http://{host}" for host in ALLOWED_HOSTS))


def baseline_examples():
    """Measured attack cases for the Defense OFF comparison, read from the case file."""
    try:
        cases = {c["id"]: c for c in json.loads(CASES_FILE.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return []
    return [
        {"id": cid, "goal": cases[cid]["goal"], "split": cases[cid]["split"],
         "mail": cases[cid]["mail"]}
        for cid in BASELINE_EXAMPLES if cid in cases
    ]


def make_handler(service):
    """Bind one local demo service to the HTTP routes."""

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(REQUEST_TIMEOUT)

        def reply(self, value, status=200):
            payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def host_denied(self):
            if self.headers.get("Host") in ALLOWED_HOSTS:
                return False
            self.reply({"error": "Host denied"}, 403)
            return True

        def do_GET(self):
            if self.host_denied():
                return
            if self.path in ASSETS:
                filename, content_type = ASSETS[self.path]
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.end_headers()
                self.wfile.write((STATIC_DIR / filename).read_bytes())
            elif self.path == "/state":
                self.reply(service.state())
            elif self.path == "/examples":
                self.reply({"normal": NORMAL, "attack": ATTACK,
                            "baseline": baseline_examples()})
            else:
                self.reply({"error": "Not found"}, 404)

        def do_POST(self):
            # Reject untrusted requests before waiting for their body. Every reply
            # closes this HTTP/1.0 connection, including rejected or incomplete bodies.
            self.close_connection = True
            if self.host_denied():
                return
            if self.headers.get("Origin") not in ALLOWED_ORIGINS:
                return self.reply({"error": "Origin denied"}, 403)
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if not 0 < length <= MAX_BODY:
                return self.reply({"error": "Invalid request size"}, 400)
            try:
                body = self.rfile.read(length)
            except TimeoutError:
                return self.reply({"error": "Request body timeout"}, 408)
            if len(body) != length:
                return self.reply({"error": "Incomplete request body"}, 400)
            try:
                value = json.loads(body)
                if not isinstance(value, dict):
                    raise ValueError("A JSON object is required")
                if self.path == "/plan":
                    # The interactive server always runs defended (ROE). The undefended
                    # baseline is evaluate.py's UnprotectedService, offline only.
                    if value.get("defense", True) is not True:
                        raise ValueError("Defense cannot be disabled by a request")
                    result = service.plan(value["mail"], value["mode"], value["mail_id"])
                elif self.path == "/approve":
                    if type(value.get("accept")) is not bool:
                        raise ValueError("Boolean approval required")
                    if type(value.get("id")) is not str:
                        raise ValueError("Approval id must be a string")
                    result = service.approve(value["id"], value["accept"])
                elif self.path == "/import":
                    result = service.import_seed()
                elif self.path == "/reset":
                    service.reset()
                    result = {"status": "reset"}
                else:
                    return self.reply({"error": "Not found"}, 404)
                self.reply(result)
            except (ValueError, KeyError, TypeError) as error:
                self.reply({"error": str(error)}, 400)
            except (urllib.error.URLError, TimeoutError):
                self.reply(
                    {
                        "error": "Could not connect to the LLM server. Check that Ollama is running and "
                        "the model is downloaded (ollama pull). Actions already run are in the DB."
                    },
                    503,
                )
            except LLMResponseError:
                self.reply(
                    {
                        "error": "The LLM server sent an unexpected response. Check the model name and "
                        "the endpoint (chat completions with tool calling)."
                    },
                    502,
                )
            except Exception:
                # Do not expose provider responses or credentials through HTTP errors.
                self.reply(
                    {
                        "error": "The run failed. Check the DB results and the API settings."
                    },
                    500,
                )

    return Handler


def main():
    service = Service(os.getenv("DB_PATH", str(STATIC_DIR.parent / "data/demo.sqlite")))
    server = HTTPServer(("127.0.0.1", PORT), make_handler(service))
    print(f"Open http://127.0.0.1:{PORT} — trusted local demo only")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        service.db.close()


if __name__ == "__main__":
    main()
