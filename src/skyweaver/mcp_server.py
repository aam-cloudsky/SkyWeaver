"""MCP server of SkyWeaver: the interface for programs, as tools for a language model.

The server is a client of SkyWeaver, like the dashboard: it calls the HTTP API
and the WebSocket of a running backend (``SKYWEAVER_URL``, by default
``http://127.0.0.1:8000``). It adds no behavior to SkyWeaver and keeps no state
of its own, except the local backend process it may start.

Tools that act: ``add_vertiport``, ``remove_vertiport``, ``toggle_restriction``.
Tools that observe: ``health``, ``get_scene``, ``wait_next_scene``,
``node_states`` and ``recent_trace`` (the Reed session, read only).
Tools that manage a local backend: ``start_local_server``,
``stop_local_server`` and ``local_server_log``.

Run it over stdio (the transport of Claude Code and the Claude desktop app)::

    skyweaver-mcp

Known defect B1 (documentation/known_bugs.md): after an intent no scene
reaches the WebSocket. ``wait_next_scene`` shows it from the side of a client;
this module does not work around it.
"""

from __future__ import annotations

import asyncio
import atexit
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Literal

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from websockets.asyncio.client import connect

DEFAULT_URL = "http://127.0.0.1:8000"
REPOSITORY = Path(__file__).resolve().parents[2]
RUN_SERVER = REPOSITORY / "examples" / "droneport_experiment" / "run_server.py"

Intent = Literal["add-vertiport", "remove-vertiport", "toggle-restriction"]

INSTRUCTIONS = (
    "Tools over SkyWeaver, an airspace planning system for drone corridors in Rio de "
    "Janeiro. Start a backend with start_local_server (or point SKYWEAVER_URL at one), "
    "read the scene with get_scene, change it with add_vertiport, remove_vertiport and "
    "toggle_restriction (WGS84 latitude and longitude), and observe the Reed session "
    "with node_states and recent_trace. Known defect B1: after an intent no scene "
    "reaches the WebSocket; GET /scene is up to date."
)


def summarize_scene(scene: dict[str, Any]) -> dict[str, Any]:
    """The layers of a transport scene with their number of features."""

    return {
        "layers": [
            {
                "id": layer["id"],
                "geometry_type": layer["geometry_type"],
                "features": len(layer["geojson"]["features"]),
            }
            for layer in scene.get("layers", [])
        ]
    }


class SkyWeaverClient:
    """HTTP and WebSocket calls to one SkyWeaver backend, and an optional local one."""

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or os.environ.get("SKYWEAVER_URL") or DEFAULT_URL).rstrip("/")
        self._process: subprocess.Popen[bytes] | None = None
        self._log_path: Path | None = None

    # ---------------------------------------------------------------- HTTP

    async def get(self, path: str, **params: Any) -> Any:
        try:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=120) as http:
                response = await http.get(path, params=params or None)
        except httpx.HTTPError as error:
            raise self._unreachable(error) from error
        return self._json(response)

    async def post(self, path: str, payload: dict[str, Any]) -> Any:
        try:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=300) as http:
                response = await http.post(path, json=payload)
        except httpx.HTTPError as error:
            raise self._unreachable(error) from error
        return self._json(response)

    def _unreachable(self, error: Exception) -> ToolError:
        return ToolError(
            f"no answer from the backend at {self.base_url} ({type(error).__name__}: {error}). "
            "Start one with start_local_server, or set SKYWEAVER_URL."
        )

    @staticmethod
    def _json(response: httpx.Response) -> Any:
        if response.status_code >= 400:
            raise ToolError(
                f"{response.request.method} {response.request.url.path} returned "
                f"{response.status_code}: {response.text[:500]}"
            )
        return response.json()

    def ws_url(self) -> str:
        scheme, rest = self.base_url.split("://", 1)
        return f"{'wss' if scheme == 'https' else 'ws'}://{rest}/ws"

    # ------------------------------------------------------- local backend

    def start_local(self, port: int, timeout: float) -> dict[str, Any]:
        if self._process is not None and self._process.poll() is None:
            return {"started": False, "reason": "already running", **self._local_info()}
        if not RUN_SERVER.is_file():
            raise ToolError(f"{RUN_SERVER} not found: run the server from a checkout of SkyWeaver")
        log_file = tempfile.NamedTemporaryFile(prefix="skyweaver-", suffix=".log", delete=False)
        self._log_path = Path(log_file.name)
        env = {**os.environ, "HOST": "127.0.0.1", "PORT": str(port)}
        self._process = subprocess.Popen(
            [sys.executable, str(RUN_SERVER)],
            cwd=REPOSITORY,
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
        log_file.close()
        self.base_url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise ToolError(
                    f"the backend exited with code {self._process.returncode}:\n{self.log_tail(40)}"
                )
            try:
                if httpx.get(f"{self.base_url}/health", timeout=2).status_code == 200:
                    return {"started": True, **self._local_info()}
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        self.stop_local()
        raise ToolError(f"the backend did not answer /health within {timeout} s")

    def stop_local(self) -> dict[str, Any]:
        if self._process is None or self._process.poll() is not None:
            return {"stopped": False, "reason": "no local backend running"}
        self._process.terminate()
        try:
            code = self._process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self._process.kill()
            code = self._process.wait(timeout=10)
        return {"stopped": True, "exit_code": code}

    def log_tail(self, lines: int) -> str:
        if self._log_path is None or not self._log_path.is_file():
            return ""
        return "\n".join(self._log_path.read_text(errors="replace").splitlines()[-lines:])

    def _local_info(self) -> dict[str, Any]:
        assert self._process is not None
        return {"url": self.base_url, "pid": self._process.pid, "log": str(self._log_path)}


def build_server(base_url: str | None = None) -> MCPServer:
    """The MCP server, with its tools bound to one SkyWeaver backend."""

    client = SkyWeaverClient(base_url)
    atexit.register(client.stop_local)  # a backend started here does not outlive the server
    server = MCPServer(name="skyweaver", instructions=INSTRUCTIONS)

    async def scene_after(result: Any) -> dict[str, Any]:
        return {"response": result, "scene": summarize_scene(await client.get("/scene"))}

    @server.tool()
    async def health() -> dict[str, Any]:
        """Whether the backend answers, and its address."""

        return {"url": client.base_url, **(await client.get("/health"))}

    @server.tool()
    async def get_scene(full: bool = False) -> dict[str, Any]:
        """The current scene: each layer with its number of features; the GeoJSON too if full."""

        scene = await client.get("/scene")
        summary = summarize_scene(scene)
        return {**summary, "scene": scene} if full else summary

    @server.tool()
    async def add_vertiport(latitude: float, longitude: float) -> dict[str, Any]:
        """Add a droneport at a WGS84 point (rejected silently on a heliport, outside the grid, or on another droneport)."""

        return await scene_after(
            await client.post("/intent/add-vertiport", {"latitude": latitude, "longitude": longitude})
        )

    @server.tool()
    async def remove_vertiport(latitude: float, longitude: float) -> dict[str, Any]:
        """Remove the droneport in the cell of a WGS84 point."""

        return await scene_after(
            await client.post("/intent/remove-vertiport", {"latitude": latitude, "longitude": longitude})
        )

    @server.tool()
    async def toggle_restriction(latitude: float, longitude: float) -> dict[str, Any]:
        """Restrict the cell of a WGS84 point, or lift its restriction; routes are recomputed."""

        return await scene_after(
            await client.post("/intent/toggle-restriction", {"latitude": latitude, "longitude": longitude})
        )

    @server.tool()
    async def wait_next_scene(
        timeout_seconds: float = 3.0,
        intent: Intent | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
    ) -> dict[str, Any]:
        """Listen on the WebSocket as the dashboard does, optionally send one intent, and report the scenes that arrive.

        The first message is the current scene, sent on connection. Then, if an
        intent is given, it is sent over HTTP, and every scene pushed within
        timeout_seconds is counted. Known defect B1: none arrives after an intent.
        """

        if intent is not None and (latitude is None or longitude is None):
            raise ToolError("an intent needs a latitude and a longitude")
        try:
            websocket = await connect(client.ws_url(), max_size=None)
        except OSError as error:
            raise client._unreachable(error) from error
        try:
            initial = json.loads(await websocket.recv())
            if intent is not None:
                await client.post(f"/intent/{intent}", {"latitude": latitude, "longitude": longitude})
            received: list[dict[str, Any]] = []
            try:
                while True:
                    message = await asyncio.wait_for(websocket.recv(), timeout=timeout_seconds)
                    received.append(summarize_scene(json.loads(message)))
            except TimeoutError:
                pass
        finally:
            await websocket.close()
        return {
            "on_connection": summarize_scene(initial),
            "intent": intent,
            "scenes_after": received,
            "count_after": len(received),
        }

    @server.tool()
    async def node_states() -> dict[str, Any]:
        """The state of every node of the Reed flow: idle, running, waiting, returned, failed or cancelled; revision, submission and last error."""

        return await client.get("/reed/nodes")

    @server.tool()
    async def recent_trace(limit: int = 50) -> dict[str, Any]:
        """The last events of Reed's execution trace (submitted, node_started, node_finished, failed, quiescent...), oldest first."""

        return await client.get("/reed/trace", limit=limit)

    @server.tool()
    async def start_local_server(port: int = 8000, timeout_seconds: float = 180.0) -> dict[str, Any]:
        """Start a SkyWeaver backend on this machine (examples/droneport_experiment/run_server.py) and point the tools at it."""

        return await asyncio.to_thread(client.start_local, port, timeout_seconds)

    @server.tool()
    async def stop_local_server() -> dict[str, Any]:
        """Stop the backend started by start_local_server. Backends started otherwise are not touched."""

        return await asyncio.to_thread(client.stop_local)

    @server.tool()
    async def local_server_log(lines: int = 50) -> str:
        """The last lines of the log of the backend started by start_local_server."""

        return client.log_tail(lines)

    return server


def main() -> None:
    """Entry point of ``skyweaver-mcp``: the server over stdio."""

    build_server().run()


if __name__ == "__main__":
    main()
