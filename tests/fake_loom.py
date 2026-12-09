"""A stand-in of the service of Loom for the tests: its protocol, no simulation.

It keeps what it was asked (descriptions, commands, closed sessions) and lets a
test push frames to the stream of a session.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect


class FakeLoom:
    def __init__(self) -> None:
        self.descriptions: dict[str, dict[str, Any]] = {}
        self.closed: list[str] = []
        self.commands: list[tuple[str, str, Any]] = []
        self.modes: dict[str, str] = {}
        self.rates: dict[str, float] = {}
        self.refuse_description: str | None = None
        self.refuse_commands = False
        self.periods: list[float] = []
        self.with_state: list[bool] = []
        self._streams: dict[str, list[asyncio.Queue[dict[str, Any]]]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self.app = self._build()

    @property
    def open_sessions(self) -> list[str]:
        return [s for s in self.descriptions if s not in self.closed]

    def push_frame(self, session: str, entities: list[dict[str, Any]], time: float) -> None:
        """Send one frame to every stream of `session` (from any thread)."""

        assert self._loop is not None
        frame = {
            "type": "frame",
            "version": 1,
            "channel": "aircraft",
            "seq": int(time),
            "time": time,
            "entities": entities,
            "state": self._state(session),
        }

        def offer() -> None:
            for queue in self._streams.get(session, []):
                queue.put_nowait(frame)

        self._loop.call_soon_threadsafe(offer)

    def _state(self, session: str) -> dict[str, Any]:
        return {
            "session": session,
            "mode": self.modes[session],
            "time": 0.0,
            "decisions": 0,
            "rate_asked": self.rates.get(session, 0.0),
            "rate_reached": self.rates.get(session, 0.0),
            "subscribers": len(self._streams.get(session, [])),
            "packages": {
                "released": 0,
                "waiting": 0,
                "in_flight": 0,
                "delivered": 0,
                "lost": 0,
            },
            "aircraft": {"active": 0, "lost": []},
            "collisions": 0,
            "droneports": {"D0": {"ready": 1, "fleet": 1, "waiting": 0}},
        }

    def _build(self) -> FastAPI:
        app = FastAPI()

        def known(session: str) -> None:
            if session not in self.descriptions or session in self.closed:
                raise HTTPException(404, f"unknown session {session!r}")

        @app.get("/health")
        def health() -> dict[str, Any]:
            return {"status": "ok", "version": 1, "sessions": len(self.open_sessions)}

        @app.post("/sessions", status_code=201)
        async def open_session(document: Any = Body(...)) -> dict[str, Any]:
            self._loop = asyncio.get_running_loop()
            if self.refuse_description is not None:
                raise HTTPException(
                    422, {"path": self.refuse_description, "message": "refused"}
                )
            session = f"s{len(self.descriptions) + 1}"
            self.descriptions[session] = document
            self.modes[session] = "idle"
            return {"session": session, "stream": f"/sessions/{session}/stream"}

        @app.get("/sessions/{session}")
        def state(session: str) -> dict[str, Any]:
            known(session)
            return self._state(session)

        @app.post("/sessions/{session}/{kind}")
        def command(
            session: str, kind: str, body: dict[str, Any] | None = Body(None)
        ) -> dict[str, Any]:
            known(session)
            if self.refuse_commands:
                raise HTTPException(409, f"cannot {kind} now")
            self.commands.append((session, kind, body))
            if kind == "start":
                self.modes[session] = "running"
                self.rates[session] = float((body or {}).get("rate", 1.0))
            elif kind == "pause":
                self.modes[session] = "paused"
            elif kind == "reset":
                self.modes[session] = "idle"
                self.rates[session] = 0.0
            else:
                raise HTTPException(404, kind)
            return self._state(session)

        @app.delete("/sessions/{session}")
        def close(session: str) -> dict[str, Any]:
            known(session)
            self.closed.append(session)
            for queue in self._streams.get(session, []):
                queue.put_nowait({"type": "closed"})
            return {"session": session, "mode": "closed"}

        @app.websocket("/sessions/{session}/stream")
        async def stream(websocket: WebSocket, session: str) -> None:
            await websocket.accept()
            queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
            self._streams.setdefault(session, []).append(queue)
            await websocket.send_json(
                {"type": "hello", "version": 1, "channels": ["aircraft"]}
            )

            async def send() -> None:
                while True:
                    message = await queue.get()
                    await websocket.send_json(message)

            sender = asyncio.create_task(send())
            try:
                while True:
                    message = await websocket.receive_json()
                    if message.get("type") == "subscribe":
                        self.periods.append(float(message.get("period", 1.0)))
                        self.with_state.append(bool(message.get("state", False)))
            except WebSocketDisconnect:
                pass
            finally:
                sender.cancel()
                self._streams[session].remove(queue)

        return app
