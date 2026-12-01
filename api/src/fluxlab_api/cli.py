"""`fluxlab` command line entry point."""

from __future__ import annotations

import argparse
import threading
import webbrowser
from pathlib import Path

import uvicorn

from fluxlab_api.main import create_app, default_web_dist


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="fluxlab", description="FluxLab: coil field simulation and visualisation")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="run the local API and serve the web UI")
    serve.add_argument("--host", default="127.0.0.1", help="interface to bind (default: local only)")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--web-dist", type=Path, default=None, help="directory of the built web UI (default: web/dist)")
    serve.add_argument("--open", action="store_true", help="open the UI in a browser once the server is up")
    args = parser.parse_args(argv)

    web_dist = args.web_dist or default_web_dist()
    if web_dist is not None and not (web_dist / "index.html").is_file():
        parser.error(f"{web_dist} does not contain index.html; build the UI with `pnpm --dir web build`")
    app = create_app(web_dist)
    url = f"http://{args.host}:{args.port}"
    print(f"FluxLab at {url}" + ("" if web_dist else "  (API only: web UI not built)"))
    if args.open:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
