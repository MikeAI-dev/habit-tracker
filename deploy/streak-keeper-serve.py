#!/usr/bin/env python3
"""Serve Streak Keeper on localhost, plus the habit JSON store."""

import hashlib
import hmac
import ipaddress
import json
import mimetypes
import os
import re
import socket
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOST = os.environ.get("STREAK_KEEPER_HOST", "127.0.0.1").strip()
if HOST.startswith("[") and HOST.endswith("]"):
    HOST = HOST[1:-1]
PORT = int(os.environ.get("STREAK_KEEPER_PORT", "8787"))


def default_data_dir():
    override = os.environ.get("STREAK_KEEPER_DATA_DIR")
    if override:
        return override
    xdg = os.environ.get("XDG_DATA_HOME")
    base = xdg if xdg else os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "streak-keeper", "data")


DATA_DIR = default_data_dir()
DATA_PATH = os.path.join(DATA_DIR, "data.json")
BAK_PATH = os.path.join(DATA_DIR, "data.json.bak")
MAX_BODY = 1000 * 1000
STORE_VERSION = 1
ID_RE = re.compile(r"^[A-Za-z0-9_\-.~:@+]{1,200}$")
LOCK = threading.Lock()

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/svg+xml", ".svg")


class StoreDamaged(Exception):
    pass


def configured_token():
    raw = os.environ.get("STREAK_KEEPER_TOKEN")
    if raw is None or raw.strip() == "":
        return ""
    return raw


def host_is_loopback(host):
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def host_is_ipv6_literal(host):
    try:
        return isinstance(ipaddress.ip_address(host), ipaddress.IPv6Address)
    except ValueError:
        return False


class ThreadingHTTPServerV6(ThreadingHTTPServer):
    # The base server creates an AF_INET socket, which cannot bind an IPv6 literal.
    address_family = socket.AF_INET6


def make_http_server(host, port, handler):
    server_cls = ThreadingHTTPServerV6 if host_is_ipv6_literal(host) else ThreadingHTTPServer
    return server_cls((host, port), handler)


def token_matches(presented, expected):
    # Fixed-length digests, so the comparison does not leak the secret's length.
    actual = hashlib.sha256(presented.encode("utf-8")).digest()
    wanted = hashlib.sha256(expected.encode("utf-8")).digest()
    return hmac.compare_digest(actual, wanted)


def now_iso():
    dt = datetime.now(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def parse_ts(value):
    if not isinstance(value, str) or not value or len(value) > 40:
        return None
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_rev(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def doc_rev(doc):
    if not isinstance(doc, dict):
        return 0
    rev = parse_rev(doc.get("rev", 0))
    return 0 if rev is None else rev


def empty_store():
    return {"version": STORE_VERSION, "docs": {}, "updatedAt": now_iso()}


def read_store(path):
    with open(path, "r", encoding="utf-8") as handle:
        obj = json.load(handle)
    if not isinstance(obj, dict) or obj.get("version") != STORE_VERSION or not isinstance(obj.get("docs"), dict):
        raise ValueError("bad store")
    return obj


def quarantine_live():
    # Rename the damaged file before any save. save_store rotates data.json onto the backup.
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    dest = os.path.join(DATA_DIR, "data.json.corrupt-%s" % stamp)
    suffix = 2
    while os.path.exists(dest):
        dest = os.path.join(DATA_DIR, "data.json.corrupt-%s-%d" % (stamp, suffix))
        suffix += 1
    os.replace(DATA_PATH, dest)
    try:
        os.chmod(dest, 0o600)
    except OSError:
        pass
    sys.stderr.write("streak-keeper: quarantined damaged habit store as %s\n" % dest)
    return dest


def restore_from_backup():
    if os.path.exists(DATA_PATH):
        raise StoreDamaged("damaged")
    store = read_store(BAK_PATH)
    save_store(store)
    sys.stderr.write("streak-keeper: restored habit store from backup\n")
    return store


def load_store():
    if os.path.exists(DATA_PATH):
        try:
            return read_store(DATA_PATH)
        except (OSError, ValueError):
            quarantine_live()
            if not os.path.exists(BAK_PATH):
                sys.stderr.write("streak-keeper: no backup is available for the damaged habit store\n")
                raise StoreDamaged("damaged")
            try:
                return restore_from_backup()
            except StoreDamaged:
                raise
            except (OSError, ValueError):
                sys.stderr.write("streak-keeper: backup habit store is unusable; damaged files were left in place\n")
                raise StoreDamaged("damaged")
    if os.path.exists(BAK_PATH):
        try:
            return restore_from_backup()
        except StoreDamaged:
            raise
        except (OSError, ValueError):
            sys.stderr.write("streak-keeper: backup habit store is unusable; damaged files were left in place\n")
            raise StoreDamaged("damaged")
    return empty_store()


def save_store(store):
    os.makedirs(DATA_DIR, mode=0o700, exist_ok=True)
    os.chmod(DATA_DIR, 0o700)
    fd, tmp = tempfile.mkstemp(prefix=".data-", suffix=".tmp", dir=DATA_DIR)
    tmp_path = tmp
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(store, handle, ensure_ascii=False, separators=(",", ":"))
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        if os.path.exists(DATA_PATH):
            os.replace(DATA_PATH, BAK_PATH)
            os.chmod(BAK_PATH, 0o600)
        os.replace(tmp, DATA_PATH)
        tmp_path = None
        os.chmod(DATA_PATH, 0o600)
        dir_fd = os.open(DATA_DIR, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


def purge_tombstones(store):
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    docs = store["docs"]
    stale = []
    for doc_id, doc in docs.items():
        if not isinstance(doc, dict) or doc.get("deleted") is not True:
            continue
        ts = parse_ts(doc.get("updatedAt"))
        if ts is not None and ts < cutoff:
            stale.append(doc_id)
    for doc_id in stale:
        del docs[doc_id]


def ensure_store():
    with LOCK:
        exists = os.path.exists(DATA_PATH) or os.path.exists(BAK_PATH)
        os.makedirs(DATA_DIR, mode=0o700, exist_ok=True)
        os.chmod(DATA_DIR, 0o700)
        if exists:
            load_store()
            return
        save_store(empty_store())


def conflict_body(current):
    if not isinstance(current, dict):
        return {"ok": False, "error": "stale", "rev": 0, "data": None, "deleted": False}
    deleted = current.get("deleted") is True
    data = None if deleted else current.get("data")
    if not isinstance(data, dict):
        data = None
    return {"ok": False, "error": "stale", "rev": doc_rev(current), "data": data, "deleted": deleted}


def public_state(store):
    docs = {}
    revs = {}
    for doc_id, doc in store["docs"].items():
        if not isinstance(doc, dict) or doc.get("deleted") is True:
            continue
        data = doc.get("data")
        if isinstance(data, dict):
            docs[doc_id] = data
            revs[doc_id] = doc_rev(doc)
    return docs, revs


def apply_write(store, doc_id, base_rev, new_data, deleting):
    purge_tombstones(store)
    current = store["docs"].get(doc_id)
    if not isinstance(current, dict):
        current = None
    if deleting and (current is None or current.get("deleted") is True):
        return ("idempotent", doc_rev(current) if current is not None else 0)
    if current is not None and current.get("deleted") is True:
        return ("conflict", conflict_body(current))
    current_rev = doc_rev(current) if current is not None else 0
    if base_rev != current_rev:
        return ("conflict", conflict_body(current))
    next_rev = current_rev + 1
    stamped = now_iso()
    if deleting:
        store["docs"][doc_id] = {"deleted": True, "rev": next_rev, "updatedAt": stamped}
    else:
        store["docs"][doc_id] = {"data": new_data, "rev": next_rev, "updatedAt": stamped}
    store["updatedAt"] = stamped
    return ("ok", next_rev)


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html") or path.endswith(".html"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self):
        if self.route_path().startswith("/api/"):
            self.handle_api("GET")
            return
        super().do_GET()

    def do_PUT(self):
        self.handle_api("PUT")

    def do_DELETE(self):
        self.handle_api("DELETE")

    def route_path(self):
        return unquote(urlparse(self.path).path)

    def send_json(self, code, obj):
        raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._sent = True
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def authorized(self):
        expected = configured_token()
        if not expected:
            return True
        header = self.headers.get("Authorization", "")
        presented = header[7:] if header.startswith("Bearer ") else ""
        return token_matches(presented, expected)

    def read_json(self):
        length = self.headers.get("Content-Length")
        if length is None:
            self.send_json(400, {"ok": False, "error": "bad json"})
            return None
        try:
            size = int(length)
        except ValueError:
            self.send_json(400, {"ok": False, "error": "bad json"})
            return None
        if size < 0 or size > MAX_BODY:
            self.send_json(400, {"ok": False, "error": "body too large"})
            self.close_connection = True
            return None
        raw = self.rfile.read(size)
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json(400, {"ok": False, "error": "bad json"})
            return None
        if not isinstance(obj, dict):
            self.send_json(400, {"ok": False, "error": "bad json"})
            return None
        return obj

    def doc_id(self):
        path = self.route_path()
        prefix = "/api/docs/"
        if not path.startswith(prefix):
            return None
        doc_id = path[len(prefix):]
        if "/" in doc_id or doc_id in (".", "..") or not ID_RE.fullmatch(doc_id):
            return False
        return doc_id

    def handle_api(self, method):
        self._sent = False
        try:
            if not self.authorized():
                self.send_json(401, {"ok": False, "error": "unauthorized"})
                return
            self.dispatch_api(method)
        except Exception as exc:
            sys.stderr.write("streak-keeper api error: %s\n" % type(exc).__name__)
            if not self._sent:
                self.send_json(500, {"ok": False, "error": "store"})

    def dispatch_api(self, method):
        path = self.route_path()
        if method == "GET" and path == "/api/health":
            self.send_json(200, {"ok": True, "version": STORE_VERSION})
            return
        if method == "GET" and path == "/api/state":
            with LOCK:
                store = load_store()
            docs, revs = public_state(store)
            self.send_json(200, {"version": STORE_VERSION, "docs": docs, "revs": revs, "serverTime": now_iso()})
            return
        if path.startswith("/api/docs/") and method in ("PUT", "DELETE"):
            doc_id = self.doc_id()
            if doc_id is False:
                self.send_json(400, {"ok": False, "error": "bad id"})
                return
            if not doc_id:
                self.send_json(404, {"ok": False, "error": "not found"})
                return
            body = self.read_json()
            if body is None:
                return
            base_rev = parse_rev(body.get("baseRev"))
            if base_rev is None:
                self.send_json(400, {"ok": False, "error": "bad baseRev"})
                return
            if method == "PUT":
                data = body.get("data")
                if not isinstance(data, dict):
                    self.send_json(400, {"ok": False, "error": "bad data"})
                    return
            else:
                data = None
            with LOCK:
                store = load_store()
                outcome, info = apply_write(store, doc_id, base_rev, data, method == "DELETE")
                if outcome == "conflict":
                    self.send_json(409, info)
                    return
                if outcome == "ok":
                    save_store(store)
            self.send_json(200, {"ok": True, "rev": info})
            return
        if path.startswith("/api/"):
            self.send_json(404, {"ok": False, "error": "not found"})
            return
        self.send_json(405, {"ok": False, "error": "method"})


def main():
    if not host_is_loopback(HOST) and not configured_token():
        sys.stderr.write(
            "streak-keeper: refusing to start because STREAK_KEEPER_HOST is not a loopback address and STREAK_KEEPER_TOKEN is unset\n"
        )
        raise SystemExit(1)
    try:
        ensure_store()
    except StoreDamaged:
        sys.stderr.write("streak-keeper: habit store is damaged and the backup cannot be used\n")
        raise SystemExit(1)
    handler = partial(Handler, directory=ROOT)
    try:
        httpd = make_http_server(HOST, PORT, handler)
    except OSError as exc:
        sys.stderr.write("streak-keeper: could not listen on %s:%s (%s)\n" % (HOST, PORT, exc.strerror or exc))
        raise SystemExit(1)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
