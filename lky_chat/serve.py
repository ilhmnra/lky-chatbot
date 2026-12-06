import argparse
import getpass
import json
import os
from functools import cached_property
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .chat import Chat, ChatUnavailable, DEFAULT_MODEL, DEFAULT_RETRIEVAL, Gemini
from .retrieval import ROOT, SourceIndex, load_sources

ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


class ChatServer(ThreadingHTTPServer):
    def __init__(self, port, model, method):
        self.model = model
        self.method = method
        super().__init__(("127.0.0.1", port), RequestHandler)

    @cached_property
    def chat(self):
        index = SourceIndex(load_sources(), semantic=self.method == "hybrid")
        return Chat(index, Gemini(self.model), self.method)


class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def send(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, status, data):
        self.send(status, "application/json; charset=utf-8", json.dumps(data, ensure_ascii=False).encode())

    def local_request(self):
        port = self.server.server_port
        if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            self.json_response(403, {"error": "Open the local chat URL directly."})
            return False
        return True

    def do_GET(self):
        if not self.local_request():
            return
        if self.path in ASSETS:
            filename, content_type = ASSETS[self.path]
            self.send(200, content_type, (ROOT / "web" / filename).read_bytes())
        elif self.path == "/api/status":
            self.json_response(200, {"live": bool(os.environ.get("GEMINI_API_KEY")), "model": self.server.model})
        elif self.path == "/api/examples":
            report = ROOT / "results/grounding-evaluation.json"
            if report.is_file():
                selected = {"school-switch", "faith-before-security", "first-stroke", "salary-follow-up",
                            "digital-coalition", "unpublished-letter"}
            else:
                report = ROOT / "results/live-evaluation.json"
                selected = {"trade-diversification", "racial-conflict", "false-premise",
                            "career-advice", "missing-evidence"}
            if not report.is_file():
                self.json_response(200, {"cases": []})
                return
            evidence = json.loads(report.read_text(encoding="utf-8"))
            self.json_response(200, {
                "model": evidence["model"],
                "cases": [row for row in evidence["cases"] if row["id"] in selected
                          and row.get("angle_match")],
            })
        else:
            self.json_response(404, {"error": "Page not found."})

    def do_POST(self):
        if not self.local_request():
            return
        if self.path != "/api/chat":
            self.json_response(404, {"error": "Page not found."})
            return
        if self.headers.get_content_type() != "application/json":
            self.json_response(415, {"error": "Expected a JSON request."})
            return
        if not os.environ.get("GEMINI_API_KEY"):
            self.json_response(503, {"error": "Live chat needs a Gemini API key. You can replay the recorded chats."})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 16_000:
                raise ValueError("Question request size is invalid.")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("Expected a question object.")
            answer = self.server.chat.answer(payload.get("question"), payload.get("previous_questions", []))
        except (UnicodeError, json.JSONDecodeError):
            self.json_response(400, {"error": "The question request was unreadable."})
        except ValueError as error:
            self.json_response(400, {"error": str(error)})
        except ChatUnavailable as error:
            self.json_response(503, {"error": str(error)})
        else:
            self.json_response(200, answer)


def main():
    parser = argparse.ArgumentParser(description="Run the local LKY web chat")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--retrieval", choices=("bm25", "hybrid"), default=DEFAULT_RETRIEVAL)
    parser.add_argument("--ask-key", action="store_true", help="Read a Gemini key without echoing or saving it")
    args = parser.parse_args()
    if args.ask_key:
        key = getpass.getpass("Gemini API key: ").strip()
        if key:
            os.environ["GEMINI_API_KEY"] = key
    with ChatServer(args.port, args.model, args.retrieval) as server:
        if os.environ.get("GEMINI_API_KEY"):
            server.chat
        print(f"Open http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
