"""The page: GET / serves the one HTML page of the app, and the files it loads from static/.

The page is installable on a phone: /manifest.webmanifest names the app and its icons.
Nothing here writes anything; the files are read from the repository as they are.
"""

from pathlib import Path

from web import ApiError, Raw

STATIC = Path(__file__).resolve().parent / "static"

TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}


def _file(name, cache="no-cache"):
    path = (STATIC / name).resolve()
    if STATIC not in path.parents or not path.is_file() or path.suffix not in TYPES:
        raise ApiError(404, "not_found", "There is no such file.")
    headers = {"Cache-Control": cache, "X-Content-Type-Options": "nosniff"}
    if path.suffix == ".html":
        headers["Referrer-Policy"] = "no-referrer"
    return Raw(200, TYPES[path.suffix], path.read_bytes(), headers)


def index(req):
    return _file("index.html")


def static(req):
    return _file(req.params[0])


def manifest(req):
    return _file("manifest.webmanifest")


def favicon(req):
    return _file("icon-192.png", cache="max-age=86400")


ROUTES = [
    ("GET", r"/", index),
    ("GET", r"/index\.html", index),
    ("GET", r"/manifest\.webmanifest", manifest),
    ("GET", r"/favicon\.ico", favicon),
    ("GET", r"/static/([A-Za-z0-9][A-Za-z0-9._-]*)", static),
]
