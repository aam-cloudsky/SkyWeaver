"""SkyWeaver and the service of Loom as local processes, with one command.

    python examples/droneport_experiment/run_with_loom.py

It starts the service of Loom, waits for it, then starts the backend of
SkyWeaver pointed at it, and stops both on Ctrl+C. The page is served by the
backend at http://127.0.0.1:8000 when the frontend was built
(`npm run build` in `frontend/`); otherwise run `npm run dev` in `frontend/`
and open the address it prints.

Where Loom is:

- LOOM_DIR: a checkout of Loom with the service (default: `../Loom`, next to
  this repository). It is started with `uv run --extra service`.
- LOOM_COMMAND: another command that starts the service, in place of the one
  above, for example `docker run --rm -p 8100:8100 loom-service`.
- LOOM_PORT (default 8100) and PORT (default 8000) set the two ports.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT_DIR = Path(__file__).resolve().parents[2]
SERVER_SCRIPT = Path(__file__).resolve().parent / "run_server.py"
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"

LOOM_PORT = int(os.environ.get("LOOM_PORT", "8100"))
PORT = int(os.environ.get("PORT", "8000"))
LOOM_DIR = Path(os.environ.get("LOOM_DIR", ROOT_DIR.parent / "Loom")).resolve()


def wait_for(url: str, process: subprocess.Popen, name: str, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise SystemExit(f"[SkyWeaver] {name} stopped with code {process.returncode}")
        try:
            with urlopen(url, timeout=2) as answer:
                if answer.status == 200:
                    return
        except (URLError, OSError):
            time.sleep(0.5)
    raise SystemExit(f"[SkyWeaver] {name} did not answer at {url} in {timeout:.0f} s")


def start_loom() -> subprocess.Popen:
    command = os.environ.get("LOOM_COMMAND")
    if command:
        print(f"[SkyWeaver] Starting the service of Loom: {command}")
        return subprocess.Popen(shlex.split(command))
    if not (LOOM_DIR / "src" / "loom" / "service").is_dir():
        raise SystemExit(
            f"[SkyWeaver] No service of Loom at {LOOM_DIR}. Set LOOM_DIR to a "
            "checkout of Loom that has src/loom/service, or LOOM_COMMAND."
        )
    print(f"[SkyWeaver] Starting the service of Loom from {LOOM_DIR}")
    return subprocess.Popen(
        [
            "uv",
            "run",
            "--extra",
            "service",
            "python",
            "-m",
            "loom.service",
            "--port",
            str(LOOM_PORT),
        ],
        cwd=LOOM_DIR,
    )


def start_backend() -> subprocess.Popen:
    environment = dict(os.environ)
    environment["SKYWEAVER_LOOM_URL"] = f"http://127.0.0.1:{LOOM_PORT}"
    environment["PORT"] = str(PORT)
    if FRONTEND_DIST.is_dir():
        environment.setdefault("SKYWEAVER_STATIC_DIR", str(FRONTEND_DIST))
    print("[SkyWeaver] Starting the backend")
    return subprocess.Popen([sys.executable, str(SERVER_SCRIPT)], env=environment)


def stop(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()


def main() -> None:
    loom: subprocess.Popen | None = None
    backend: subprocess.Popen | None = None
    try:
        loom = start_loom()
        wait_for(f"http://127.0.0.1:{LOOM_PORT}/health", loom, "the service of Loom", 120)
        backend = start_backend()
        wait_for(f"http://127.0.0.1:{PORT}/health", backend, "the backend", 180)
        if FRONTEND_DIST.is_dir():
            print(f"[SkyWeaver] Ready. Open http://127.0.0.1:{PORT}")
        else:
            print(
                "[SkyWeaver] Ready. The frontend is not built: run `npm run dev` in "
                "frontend/ and open the address it prints."
            )
        while loom.poll() is None and backend.poll() is None:
            time.sleep(1.0)
    except KeyboardInterrupt:
        print("\n[SkyWeaver] Stopping")
    finally:
        # The backend first: it closes its session in the service of Loom.
        stop(backend)
        stop(loom)


if __name__ == "__main__":
    main()
