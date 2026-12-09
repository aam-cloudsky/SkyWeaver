"""The relay of the frames of Loom to the browsers.

Frames do not pass through the flow of Reed. The relay runs outside it: it
subscribes to the stream of the present session of Loom, projects each
position from the local frame (meters) to longitude and latitude, joins the
state of the run, and hands the latest message to whoever listens. The
backend sends it to each browser on `/ws/traffic`, latest message only.

A thread with its own event loop holds the connection to Loom, so a slow
stream or a lost service never blocks the server.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import threading
from collections.abc import Callable
from typing import Any

import websockets

from skyweaver.model.loom import LoomSession
from skyweaver.units.loom import client

logger = logging.getLogger(__name__)

POLL_PERIOD = 0.5
"""Real seconds between two readings of the state of the run."""
FRAMES_PER_SECOND = 8.0
"""Frames wanted for each real second, whatever the rate of the run."""
SHORTEST_PERIOD = 1.0 / 15.0
"""Simulated seconds of one decision interval of Loom: no frame is closer."""
RUN_KEYS = (
    "mode",
    "time",
    "rate_asked",
    "rate_reached",
    "packages",
    "aircraft",
    "collisions",
    "droneports",
)


def frame_period(asked: float, reached: float = 0.0) -> float:
    """Simulated seconds between frames so that they arrive about 8 times a second.

    The run may be slower than the rate asked. The period then follows the rate
    reached: with the rate asked alone, a run asked at 20 and running at 2 would
    send a frame every 1.25 real seconds. The period is a whole number of
    decision intervals, so that a small change of the rate reached does not
    change it.
    """

    if asked <= 0.0:
        return 1.0
    rate = min(asked, reached) if reached > 0.0 else asked
    intervals = max(1, round(rate / FRAMES_PER_SECOND / SHORTEST_PERIOD))
    return intervals * SHORTEST_PERIOD


class LoomRelay:
    def __init__(self, to_wgs84: Callable[[float, float], tuple[float, float]]) -> None:
        self._to_wgs84 = to_wgs84
        self._listeners: list[Callable[[dict[str, Any]], None]] = []
        self._latest: dict[str, Any] = self._message(LoomSession(), None, None)
        self._lock = threading.Lock()
        self._loop = asyncio.new_event_loop()
        self._task: asyncio.Task[None] | None = None
        self._thread = threading.Thread(
            target=self._loop.run_forever, name="loom-relay", daemon=True
        )
        self._thread.start()

    # Called from other threads ------------------------------------------------

    def latest(self) -> dict[str, Any]:
        with self._lock:
            return self._latest

    def listen(self, listener: Callable[[dict[str, Any]], None]) -> None:
        """Call `listener` with each new message, on the thread of the relay."""

        self._listeners.append(listener)

    def follow(self, session: LoomSession) -> None:
        """Leave the present stream and follow the one of `session`."""

        self._loop.call_soon_threadsafe(self._switch, session)

    def close(self) -> None:
        if not self._thread.is_alive():
            return

        async def stop() -> None:
            if self._task is not None:
                self._task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._task

        with contextlib.suppress(RuntimeError):
            asyncio.run_coroutine_threadsafe(stop(), self._loop).result(timeout=5.0)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=5.0)
        self._loop.close()

    # On the thread of the relay -----------------------------------------------

    def _switch(self, session: LoomSession) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None
        self._emit(self._message(session, None, None))
        if session.status == "ready":
            self._task = self._loop.create_task(self._pump(session))

    def _emit(self, message: dict[str, Any]) -> None:
        with self._lock:
            self._latest = message
        for listener in list(self._listeners):
            try:
                listener(message)
            except Exception:  # a listener must never stop the relay
                logger.exception("A listener of the relay of Loom failed")

    def _message(
        self,
        session: LoomSession,
        frame: dict[str, Any] | None,
        state: dict[str, Any] | None,
    ) -> dict[str, Any]:
        aircraft = []
        if frame is not None:
            for entity in frame.get("entities", ()):
                longitude, latitude = self._to_wgs84(entity["x"], entity["y"])
                aircraft.append(
                    {
                        "id": entity["id"],
                        "lon": round(longitude, 7),
                        "lat": round(latitude, 7),
                        "state": entity["state"],
                    }
                )
        return {
            "type": "traffic",
            "loom": session.status,
            "detail": session.detail,
            "session": session.session,
            "corridors": session.corridors,
            "seq": None if frame is None else frame.get("seq"),
            "time": 0.0 if frame is None else frame.get("time", 0.0),
            "aircraft": aircraft,
            "run": {} if state is None else {key: state.get(key) for key in RUN_KEYS},
        }

    async def _pump(self, session: LoomSession) -> None:
        address = (
            session.url.replace("https://", "wss://").replace("http://", "ws://")
            + session.stream
        )
        frame: dict[str, Any] | None = None
        state: dict[str, Any] | None = None
        try:
            # A local or internal address: no proxy of the environment.
            async with websockets.connect(address, proxy=None) as stream:
                await stream.recv()  # hello
                period = 1.0
                await stream.send(json.dumps({"type": "subscribe", "period": period}))

                async def poll() -> None:
                    nonlocal state, period
                    while True:
                        try:
                            state = await client.read_state(
                                session.url, session.session
                            )
                            wanted = frame_period(
                                float(state.get("rate_asked") or 0.0),
                                float(state.get("rate_reached") or 0.0),
                            )
                            if abs(wanted - period) > 1e-9:
                                await stream.send(
                                    json.dumps({"type": "subscribe", "period": wanted})
                                )
                                period = wanted
                            self._emit(self._message(session, frame, state))
                        except (client.LoomUnreachable, client.LoomRefused) as error:
                            # One reading failed: keep the last state and try again.
                            logger.warning("The state of Loom was not read: %s", error)
                        await asyncio.sleep(POLL_PERIOD)

                poller = asyncio.create_task(poll())
                try:
                    async for text in stream:
                        message = json.loads(text)
                        if message.get("type") == "frame":
                            frame = message
                            self._emit(self._message(session, frame, state))
                        elif message.get("type") == "closed":
                            break
                finally:
                    poller.cancel()
                    try:
                        await poller
                    except asyncio.CancelledError:
                        pass
                    except Exception:
                        logger.exception("The reading of the state of Loom stopped")
        except asyncio.CancelledError:
            raise
        except Exception as error:
            lost = LoomSession(
                status="unreachable",
                url=session.url,
                detail=f"the stream of Loom ended: {type(error).__name__}: {error}",
            )
            self._emit(self._message(lost, None, None))
            return
        ended = LoomSession(
            status="unreachable", url=session.url, detail="the session of Loom was closed"
        )
        self._emit(self._message(ended, None, None))
