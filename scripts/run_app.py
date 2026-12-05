"""Cross-platform one-command startup for BondIQ (builds frontend if missing, initializes SQLite + sample data, serves app)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = PROJECT_ROOT / "frontend"
DIST_INDEX = FRONTEND_DIR / "dist" / "index.html"


def ensure_frontend_built() -> None:
    if DIST_INDEX.exists():
        return
    npm_cmd = shutil.which("npm.cmd" if os.name == "nt" else "npm") or shutil.which("npm")
    if npm_cmd is None:
        raise RuntimeError("npm is required to build frontend/dist when not pre-built.")

    node_modules = FRONTEND_DIR / "node_modules"
    if not node_modules.exists():
        print("Installing pinned frontend packages (npm ci)...")
        subprocess.run([npm_cmd, "ci", "--no-audit", "--no-fund"], cwd=str(FRONTEND_DIR), check=True)

    print("Building production frontend bundle...")
    subprocess.run([npm_cmd, "run", "build"], cwd=str(FRONTEND_DIR), check=True)


def main() -> int:
    ensure_frontend_built()
    host = os.getenv("BONDIQ_HOST", "127.0.0.1")
    port = os.getenv("BONDIQ_PORT", "8000")
    print(f"Starting BondIQ at http://{host}:{port} (API docs: http://{host}:{port}/docs)")
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.app.main:app",
        "--host",
        host,
        "--port",
        port,
    ]
    return subprocess.call(cmd, cwd=str(PROJECT_ROOT))


if __name__ == "__main__":
    raise SystemExit(main())
