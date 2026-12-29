"""Serve the production web build and API together on loopback."""

import getpass
import os
import secrets
import sys
from pathlib import Path

import uvicorn
from fastapi.staticfiles import StaticFiles

from api.desk import app


def configure_session():
    """Use an ephemeral signing secret when running the inbox on this machine."""
    if not os.getenv("TICKETSENSE_ACCESS_HASH"):
        os.environ["TICKETSENSE_ACCESS_HASH"] = secrets.token_hex(32)
    if not os.getenv("GROQ_API_KEY") and sys.stdin.isatty() and sys.stderr.isatty():
        key = getpass.getpass("Groq API key (hidden, press Enter for manual replies only) ").strip()
        if key:
            os.environ["GROQ_API_KEY"] = key


def main():
    dist = Path(__file__).resolve().parents[1] / "dist"
    if not (dist / "index.html").is_file():
        raise SystemExit("Build the inbox first with npm ci and npm run build.")
    configure_session()
    app.mount("/", StaticFiles(directory=dist, html=True))
    uvicorn.run(app, host="127.0.0.1", port=8451, access_log=False)


if __name__ == "__main__":
    main()
