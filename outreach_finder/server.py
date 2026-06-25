from __future__ import annotations

import argparse
import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .email_intel import analyze_lead
from .parsing import parse_leads
from .storage import Store


PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_ROOT = PROJECT_ROOT / "web"
DB_PATH = PROJECT_ROOT / "data" / "outreach.db"
STORE = Store(DB_PATH)


class OutreachHandler(BaseHTTPRequestHandler):
    server_version = "OutreachCopilot/0.1"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self._json({"ok": True, "service": "outreach-copilot"})
            return
        if parsed.path == "/api/summary":
            self._json(STORE.summary())
            return
        if parsed.path == "/api/leads":
            query = parse_qs(parsed.query)
            leads = STORE.list_leads(
                status=query.get("status", [""])[0],
                query=query.get("q", [""])[0],
            )
            self._json({"leads": leads})
            return
        if parsed.path.startswith("/api/leads/"):
            lead_id = _parse_id(parsed.path)
            lead = STORE.get_lead(lead_id)
            if not lead:
                self._json({"error": "Lead not found"}, HTTPStatus.NOT_FOUND)
                return
            self._json({"lead": lead})
            return
        if parsed.path == "/api/export.csv":
            csv_text = STORE.export_csv()
            self._send(
                csv_text.encode("utf-8"),
                "text/csv; charset=utf-8",
                extra_headers={"Content-Disposition": 'attachment; filename="outreach_leads.csv"'},
            )
            return
        self._static(parsed.path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/analyze":
            payload = self._read_json()
            raw_text = str(payload.get("raw_text", "")).strip()
            source_url = str(payload.get("source_url", "")).strip()
            smtp_check = bool(payload.get("smtp_check", False))
            if not raw_text:
                self._json({"error": "raw_text is required"}, HTTPStatus.BAD_REQUEST)
                return
            parsed_leads = parse_leads(raw_text, source_url=source_url)
            saved = []
            for lead in parsed_leads:
                analysis = analyze_lead(lead, smtp_check=smtp_check)
                saved.append(STORE.save_analysis(lead, analysis))
            self._json({"leads": saved, "summary": STORE.summary()})
            return
        if parsed.path == "/api/clear":
            STORE.clear()
            self._json({"ok": True, "summary": STORE.summary()})
            return
        self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def log_message(self, format: str, *args: object) -> None:
        return

    def _static(self, path: str) -> None:
        if path == "/":
            path = "/index.html"
        target = (WEB_ROOT / path.lstrip("/")).resolve()
        if WEB_ROOT.resolve() not in target.parents and target != WEB_ROOT.resolve():
            self._json({"error": "Invalid path"}, HTTPStatus.BAD_REQUEST)
            return
        if not target.exists() or not target.is_file():
            self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
            return
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self._send(target.read_bytes(), content_type)

    def _read_json(self) -> dict:
        length = int(self.headers.get("content-length", "0") or "0")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return {}

    def _json(self, data: dict, status: HTTPStatus = HTTPStatus.OK) -> None:
        self._send(json.dumps(data, indent=2).encode("utf-8"), "application/json; charset=utf-8", status)

    def _send(
        self,
        body: bytes,
        content_type: str,
        status: HTTPStatus = HTTPStatus.OK,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(int(status))
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)


def _parse_id(path: str) -> int:
    try:
        return int(path.rstrip("/").rsplit("/", 1)[-1])
    except ValueError:
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Outreach Copilot local app.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8030)
    args = parser.parse_args()

    httpd = ThreadingHTTPServer((args.host, args.port), OutreachHandler)
    print(f"Outreach Copilot running at http://{args.host}:{args.port}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()

