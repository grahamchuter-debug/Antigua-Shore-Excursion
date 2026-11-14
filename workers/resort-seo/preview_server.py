#!/usr/bin/env python3
"""Loopback-only preview server for the resort day-pass SEO previews of one site.

    python3 <resort-seo dir>/preview_server.py [--port N]

  /resort-day-passes/*  generated previews (outside the repo, site.json out_dir)
  /rfad-seo/*           this folder's assets/
  /rfad/*               the resort Worker's booking-form assets (sites with a booking panel)
  everything else       the site's existing static files, read-only (static file types only;
                        dotfiles, workers/, scripts/ and .git are refused)

Every response carries X-Robots-Tag: noindex, nofollow. GET/HEAD only. Nothing is written.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
CFG = json.loads((HERE / "site.json").read_text(encoding="utf-8"))
ROOT = (HERE / CFG["repo_root_rel"]).resolve()
OUT = Path(CFG["out_dir"]).expanduser().resolve()
STATIC_ROOT = (Path(CFG["static_root"]).expanduser() if CFG.get("static_root") else ROOT).resolve()
RFAD = (ROOT / CFG["rfad_assets_rel"]).resolve() if CFG.get("rfad_assets_rel") else None
STATIC_TYPES = {".html", ".css", ".js", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".avif", ".ico", ".woff", ".woff2", ".txt", ".xml"}
FORBIDDEN = Path("/__forbidden__")


def safe(base: Path, rel: str) -> Path:
    if any(part.startswith(".") for part in rel.split("/") if part):
        return FORBIDDEN
    target = (base / rel).resolve()
    if target != base and base not in target.parents:
        return FORBIDDEN
    if target.is_dir():
        target = target / "index.html"
    if target.suffix.lower() not in STATIC_TYPES:
        return FORBIDDEN
    return target


class Handler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path: str) -> str:
        clean = path.split("?", 1)[0].split("#", 1)[0]
        for prefix in CFG.get("preview_prefixes", ["/resort-day-passes"]):
            if clean == prefix or clean.startswith(prefix + "/"):
                return str(safe(OUT, clean.lstrip("/")))
        if clean.startswith("/rfad-seo/"):
            return str(safe(HERE / "assets", clean[len("/rfad-seo/"):]))
        if clean.startswith("/rfad/") and RFAD:
            return str(safe(RFAD, clean[len("/rfad/"):]))
        rel = clean.lstrip("/")
        if rel.split("/", 1)[0] in {"workers", "scripts", "resort-seo", "node_modules", "shared"}:
            return str(FORBIDDEN)
        return str(safe(STATIC_ROOT, rel))

    def end_headers(self) -> None:
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_POST(self) -> None:  # noqa: N802
        self.send_error(405)

    do_PUT = do_DELETE = do_PATCH = do_POST

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("seo-preview %s\n" % (fmt % args))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=CFG["preview_port"])
    args = ap.parse_args()
    if not (OUT / "manifest.json").is_file():
        raise SystemExit("run generate_seo_pages.py first")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), functools.partial(Handler, directory=str(STATIC_ROOT)))
    print(f"{CFG['site_key']} SEO preview on http://localhost:{args.port}/ (noindex, test preview)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
