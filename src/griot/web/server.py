"""griot-web: the thread map in a browser. Standard library only.

Binds to 127.0.0.1 by default. There is no login, so only bind wider (e.g. a
Tailscale address) on a network you trust. Every POST must carry the
`X-Griot: 1` header: browsers will not send a custom header cross-site without
a CORS preflight this server never answers, so other web pages cannot write to
the vault through it.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from griot.config import Config, load_config
from griot.threads import opens
from griot.web import actions, state

STATIC = Path(__file__).parent / "static"
_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
          ".css": "text/css; charset=utf-8", ".json": "application/manifest+json",
          ".svg": "image/svg+xml"}
MAX_BODY = 16 * 1024


_HEX = re.compile(r"#[0-9A-Fa-f]{6}")


def render_index(html: str, colors: dict[str, str]) -> str:
    """The theme's tokens as CSS variables, so the page carries no colours of its own."""
    safe = {k: v for k, v in colors.items() if re.fullmatch(r"[a-z_]+", k) and _HEX.fullmatch(v)}
    css = ":root{" + "".join(f"--{k}:{v};" for k, v in safe.items()) + "}"
    return html.replace("{{PALETTE}}", css).replace("{{THEME_BG}}", safe.get("bg", "black"))


def make_handler(cfg: Config, clock=datetime.now, opens_store: Path = opens.DEFAULT_STORE):
    class Handler(BaseHTTPRequestHandler):
        server_version = "griot-web"

        def log_message(self, fmt, *args):   # quiet; errors still reach stderr below
            pass

        # --- plumbing ---

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data) -> None:
            self._send(status, json.dumps(data).encode(), "application/json")

        def _error(self, status: int, message: str) -> None:
            self._json(status, {"error": message})

        def _thread(self, raw: str | None) -> Path | None:
            path = state.resolve_id(raw or "", cfg.tasks_path)
            if path is None:
                self._error(HTTPStatus.NOT_FOUND, "no such thread")
            return path

        def _body(self) -> dict | None:
            if self.headers.get("X-Griot") != "1":
                self._error(HTTPStatus.FORBIDDEN, "missing X-Griot header")
                return None
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length > MAX_BODY:
                self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "body too large")
                return None
            try:
                data = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._error(HTTPStatus.BAD_REQUEST, "body is not JSON")
                return None
            if not isinstance(data, dict):
                self._error(HTTPStatus.BAD_REQUEST, "body must be an object")
                return None
            return data

        # --- routes ---

        def do_GET(self) -> None:
            url = urlparse(self.path)
            q = parse_qs(url.query)
            try:
                if url.path == "/api/state":
                    return self._json(HTTPStatus.OK, state.snapshot(cfg, clock(), opens_store))
                if url.path == "/api/thread":
                    path = self._thread(q.get("id", [None])[0])
                    if path:
                        self._json(HTTPStatus.OK, state.detail(cfg, path, clock()))
                    return
                if url.path == "/api/chips":
                    path = self._thread(q.get("id", [None])[0])
                    if path:
                        self._json(HTTPStatus.OK, actions.chips(path, clock()))
                    return
                if url.path == "/api/theme":
                    return self._json(HTTPStatus.OK, state.palette(cfg))
                self._static(url.path)
            except Exception as e:   # one bad note must not take the page down
                print(f"griot-web: GET {url.path}: {e!r}", file=sys.stderr)
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "could not read the vault")

        def do_POST(self) -> None:
            url = urlparse(self.path)
            data = self._body()
            if data is None:
                return
            path = self._thread(data.get("id"))
            if path is None:
                return
            now = clock()
            try:
                if url.path == "/api/step":
                    actions.set_step(path, int(data.get("index", -1)), bool(data.get("done")), now)
                elif url.path == "/api/park":
                    back = str(data.get("back_when", "")).strip()
                    if not back:
                        return self._error(HTTPStatus.BAD_REQUEST, "parking needs a back-when")
                    actions.park(path, back, (data.get("next") or None))
                elif url.path == "/api/kill":
                    actions.kill(path)
                elif url.path == "/api/resume":
                    actions.resume(path)
                elif url.path == "/api/open":
                    opens.record(path, now, opens_store)
                else:
                    return self._error(HTTPStatus.NOT_FOUND, "no such action")
            except (ValueError, TypeError) as e:
                return self._error(HTTPStatus.BAD_REQUEST, str(e))
            except OSError as e:
                print(f"griot-web: POST {url.path}: {e!r}", file=sys.stderr)
                return self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "could not write the note")
            self._json(HTTPStatus.OK, {"ok": True})

        def _static(self, path: str) -> None:
            name = "index.html" if path in ("", "/") else path.lstrip("/")
            target = (STATIC / name).resolve()
            if target.parent != STATIC.resolve() or not target.is_file():
                return self._error(HTTPStatus.NOT_FOUND, "not found")
            body = target.read_bytes()
            if target.name == "index.html":
                body = render_index(body.decode(), state.palette(cfg)).encode()
            self._send(HTTPStatus.OK, body, _TYPES.get(target.suffix, "application/octet-stream"))

    return Handler


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="griot-web", description="The thread map in a browser.")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8737)
    ap.add_argument("--config", type=Path, default=None, help="config.toml (default ~/.config/griot)")
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    if not cfg.tasks_path.is_dir():
        print(f"griot-web: no tasks folder at {cfg.tasks_path}", file=sys.stderr)
        return 1
    server = ThreadingHTTPServer((args.host, args.port), make_handler(cfg))
    print(f"griot-web: http://{args.host}:{args.port}  ({cfg.tasks_path})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
