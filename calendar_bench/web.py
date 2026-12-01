"""Loopback-only, single-operator HTTP review studio. No external web assets."""
import csv
import json
import re
import shutil
import tempfile
import threading
from contextlib import contextmanager
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .audit import run_audit
from .engine import inspect_input
from .samples import make_sample

ASSETS = Path(__file__).with_name("static")
FILES = ("ledger.csv", "stats.csv", "date.nc", "year.nc", "methods.md", "frozen.json", "manifest.json")
MIME = {".nc": "application/x-netcdf", ".csv": "text/csv; charset=utf-8", ".md": "text/markdown; charset=utf-8", ".json": "application/json", ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript"}
CALENDARS = ("360_day", "noleap", "proleptic_gregorian")
MAX_UPLOAD = 12 * 1024 * 1024


class Studio(BaseHTTPRequestHandler):
    server_version = "CalendarBench"

    def log_message(self, fmt, *args):
        # Do not persist filenames, audit data or request URLs.
        return

    def _response(self, body, kind, status=200, download=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status=200):
        self._response(json.dumps(data, allow_nan=False).encode(), MIME[".json"], status)

    def _guard(self, write=False):
        host = self.headers.get("Host", "")
        port = self.server.server_address[1]
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self._json({"error": "Use the local URL printed by the studio."}, 403)
            return False
        if self.headers.get("Sec-Fetch-Site") == "cross-site" or (write and (
            self.headers.get("Origin") != f"http://{host}" or self.headers.get("X-Bench-Request") != "studio"
        )):
            self._json({"error": "Requests must come from this local review studio."}, 403)
            return False
        return True

    def do_GET(self):
        if not self._guard():
            return
        path = urlsplit(self.path).path
        static = {"/": "index.html", "/studio.css": "studio.css", "/studio.js": "studio.js"}
        if path in static:
            file = ASSETS / static[path]
            self._response(file.read_bytes(), MIME[file.suffix])
            return
        parts = path.split("/")
        if len(parts) == 4 and parts[1] == "download" and re.fullmatch("[a-f0-9]{32}", parts[2]) and parts[3] in FILES:
            with self.server.lock:
                file = self.server.root / parts[2] / "last" / parts[3]
                if file.is_file():
                    self._response(file.read_bytes(), MIME[file.suffix], download=file.name)
                    return
        self._json({"error": "No matching artifact. Run the comparison first."}, 404)

    def do_POST(self):
        if not self._guard(write=True):
            return
        route = urlsplit(self.path).path
        if route not in ("/api/demo", "/api/upload", "/api/run"):
            self._json({"error": "Unknown action."}, 404)
            return
        try:
            size = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            size = -1
        if size < 1 or size > (MAX_UPLOAD if route == "/api/upload" else 16384):
            self._json({"error": "Empty or oversized request. Studio uploads are limited to 12 MiB."}, 413)
            return
        if not self.server.lock.acquire(blocking=False):
            self._json({"error": "Another operation is in progress. Try again after it completes."}, 409)
            return
        key = self.headers.get("X-Bench-Session", "")
        if not re.fullmatch("[a-f0-9]{32}", key):
            self.server.lock.release()
            self._json({"error": "Reload the studio to start a local review session."}, 400)
            return
        root = self.server.root / key
        try:
            body = self.rfile.read(size)
            if key not in self.server.sessions:
                if route == "/api/run":
                    raise ValueError("Session expired. Load the source again.")
                if len(self.server.sessions) >= 8:
                    oldest, _ = self.server.sessions.popitem(last=False)
                    shutil.rmtree(self.server.root / oldest)
                root.mkdir()
                self.server.sessions[key] = None
            self.server.sessions.move_to_end(key)
            with tempfile.TemporaryDirectory(dir=root) as stage:
                stage = Path(stage)
                if route in ("/api/demo", "/api/upload"):
                    source = stage / "input.nc"
                    if route == "/api/demo":
                        cal = json.loads(body)["calendar"]
                        if cal not in CALENDARS:
                            raise ValueError("Choose a supported sample calendar.")
                        make_sample(cal, source)
                    else:
                        if body[:4] not in (b"CDF\x01", b"CDF\x02"):
                            raise ValueError("Use a classic NetCDF3 file (CDF-1 or CDF-2). Other containers are not accepted by the studio.")
                        source.write_bytes(body)
                    info = inspect_input(source)
                    if len(info["variables"]) > 32 or info["days"] > 30000:
                        raise ValueError("This series exceeds the interactive limit (32 variables and 30,000 days). Use the CLI.")
                    source.replace(root / "input.nc")
                    self.server.sessions[key] = info
                    self._json(info)
                else:
                    config = json.loads(body)
                    info = self.server.sessions[key]
                    if not info:
                        raise ValueError("Choose a sample or load your NetCDF first.")
                    roles = config.get("variables")
                    if not isinstance(roles, dict) or not roles:
                        raise ValueError("Give at least one variable an explicit role.")
                    if len(roles) * info["days"] > 30000:
                        raise ValueError("The studio supports 30,000 selected variable-days. Select fewer variables or use the CLI.")
                    out = stage / "result"
                    run_audit(root / "input.nc", config, out)
                    def rows(name):
                        with (out / name).open(encoding="utf-8", newline="") as fp:
                            return list(csv.DictReader(fp))
                    payload = {"ledger": rows("ledger.csv"), "stats": rows("stats.csv"), "files": list(FILES),
                               "source": info["source_calendar"], "config": config}
                    # Only replace a completed result after the new run is readable.
                    if (root / "last").exists():
                        (root / "last").rename(stage / "previous")
                    try:
                        out.rename(root / "last")
                    except OSError:
                        if (stage / "previous").exists():
                            (stage / "previous").rename(root / "last")
                        raise
                    self._json(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            self._json({"error": str(exc).replace(str(root), "<session>")[:550] or "Could not read this dataset."}, 422)
        finally:
            self.server.lock.release()


@contextmanager
def studio_server(host="127.0.0.1", port=8765):
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("The review studio only binds to loopback.")
    with tempfile.TemporaryDirectory(prefix="calendar-bench-") as root:
        with ThreadingHTTPServer(("127.0.0.1", port), Studio) as server:
            server.root, server.lock, server.sessions = Path(root), threading.Lock(), OrderedDict()
            yield server


def serve(host="127.0.0.1", port=8765):
    with studio_server(host, port) as server:
        print(f"Calendar Bench: http://127.0.0.1:{server.server_address[1]}/  (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
