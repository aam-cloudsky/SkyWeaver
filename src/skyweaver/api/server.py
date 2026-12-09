import asyncio
import logging
import os
from concurrent.futures import Future
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from importlib.metadata import version
from fastapi.middleware.cors import CORSMiddleware

from pydantic import BaseModel


from skyweaver.application.intents.toggle_restriction import (
    ToggleRestriction,
)
from skyweaver.application.intents.add_vertiport import (
    AddVertiport,
)
from skyweaver.application.intents.remove_vertiport import (
    RemoveVertiport,
)
from skyweaver.application.runtime.materialization.scene_materializer import (
    SceneSnapshot,
)
from skyweaver.api.loom_relay import LoomRelay
from skyweaver.model.loom import RunState
from skyweaver.units.loom.parameters import LoomParameters

# A directory with the built frontend (`npm run build`), served at `/`.
STATIC_VARIABLE = "SKYWEAVER_STATIC_DIR"

PACKAGE_NAME = "skyweaver"
logger = logging.getLogger(__name__)


class ToggleRestrictionPayload(BaseModel):

    latitude: float

    longitude: float


class AddVertiportPayload(BaseModel):

    latitude: float

    longitude: float


class RemoveVertiportPayload(BaseModel):

    latitude: float

    longitude: float


class StartRunPayload(BaseModel):

    rate: float | None = None


# ======================================================
# IMPORTANT ARCHITECTURAL NOTE
# ======================================================
#
# Flow values are NOT serialized as raw runtime objects.
#
# The frontend must receive frontend-safe projections only.
#
# Example:
# - HexGrid itself should never be transmitted.
# - Instead, the scene exposes projected representations:
#     - restricted cells
#     - routes
#     - terminals
#     - bounds
#
# Serialization therefore acts as an application projection layer.
#
# This prevents:
# - leaking runtime internals;
# - gigantic websocket payloads;
# - circular references;
# - frontend coupling to runtime structures.
#
# ======================================================
class SkyWeaverBackend:
    def __init__(self):

        self._scene: dict = {"layers": []}

        self._published_scene = self._scene
        self._connections: set[asyncio.Queue[dict]] = set()
        # Aircraft frames follow another rule than scenes: latest only.
        self._traffic_connections: set[asyncio.Queue[dict]] = set()
        self._relay: LoomRelay | None = None

    def _on_scene_update(self, _scene: SceneSnapshot) -> None:
        # Reed calls this on the thread that dispatched the intent.
        payload = self._context.get_transport_scene()
        self._scene = payload
        publication = asyncio.run_coroutine_threadsafe(
            self._publish_scene(payload), self._event_loop
        )
        publication.add_done_callback(self._report_publication_failure)

    async def _publish_scene(self, scene: dict) -> None:
        # Keep the initial scene and all subscriber queues on the server loop.
        self._published_scene = scene
        for queue in self._connections:
            queue.put_nowait(scene)

    def _on_traffic(self, message: dict) -> None:
        # The relay calls this on its own thread.
        if not self._event_loop.is_closed():
            self._event_loop.call_soon_threadsafe(self._offer_traffic, message)

    def _offer_traffic(self, message: dict) -> None:
        for queue in self._traffic_connections:
            if queue.full():
                queue.get_nowait()  # a newer message replaces one not yet sent
            queue.put_nowait(message)

    def _simulation_state(self) -> dict:
        loom = self._context.loom_session()
        latest = self._relay.latest() if self._relay is not None else {}
        same = latest.get("session") == loom.session and loom.status == "ready"
        return {
            "loom": latest.get("loom", loom.status) if same else loom.status,
            "detail": latest.get("detail", loom.detail) if same else loom.detail,
            "session": loom.session,
            "corridors": loom.corridors,
            "rate": self._default_rate,
            "run": latest.get("run", {}) if same else {},
        }

    def _run(self, kind: str, rate: float) -> dict:
        answer: RunState = self._context.run_command(kind, rate)
        if answer.status == "ok":
            state = self._simulation_state()
            state["run"] = {
                key: answer.state.get(key)
                for key in (
                    "mode",
                    "time",
                    "rate_asked",
                    "rate_reached",
                    "packages",
                    "aircraft",
                    "collisions",
                    "droneports",
                )
            }
            return state
        if answer.status == "refused":
            raise HTTPException(409, answer.detail)
        raise HTTPException(503, answer.detail or "Loom is not reachable")

    @staticmethod
    def _report_publication_failure(publication: Future[None]) -> None:
        if publication.cancelled():
            return
        error = publication.exception()
        if error is not None:
            logger.error("Could not publish the SkyWeaver scene", exc_info=error)

    def create_app(self, context):
        self._context = context
        self._default_rate = LoomParameters.from_configuration(
            context.configuration()
        ).rate

        @asynccontextmanager
        async def lifespan(app: FastAPI):
            self._event_loop = asyncio.get_running_loop()
            self._scene = self._published_scene = context.get_transport_scene()
            self._relay = LoomRelay(context.local_frame_to_wgs84())
            self._relay.listen(self._on_traffic)
            try:
                context.subscribe_scene(self._on_scene_update)
                context.subscribe_loom(self._relay.follow)
                yield
            finally:
                # Closing also removes the subscriber and joins Reed's threads.
                await asyncio.to_thread(context.close)
                await asyncio.to_thread(self._relay.close)

        app = FastAPI(
            title=PACKAGE_NAME,
            version=version(PACKAGE_NAME),
            lifespan=lifespan,
        )

        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

        @app.get("/health")
        def health():

            return {"status": "ok"}

        @app.get("/scene")
        def get_scene():

            return self._scene

        # Read-only observation of the Reed session (issue of the MCP server).
        @app.get("/reed/nodes")
        def reed_nodes():

            return {"nodes": context.node_states()}

        @app.get("/reed/trace")
        def reed_trace(limit: int = Query(50, ge=1, le=1000)):

            return {"events": context.recent_trace(limit)}

        @app.websocket("/ws")
        async def websocket_endpoint(websocket: WebSocket):
            await websocket.accept()
            scenes: asyncio.Queue[dict] = asyncio.Queue()
            scenes.put_nowait(self._published_scene)
            self._connections.add(scenes)

            async def send_scenes() -> None:
                while True:
                    await websocket.send_json(await scenes.get())

            try:
                async with asyncio.TaskGroup() as tasks:
                    tasks.create_task(send_scenes())
                    while True:
                        await websocket.receive_text()
            except* WebSocketDisconnect:
                pass
            finally:
                self._connections.discard(scenes)

        # Frames of aircraft, relayed from the service of Loom. Only the
        # latest message is kept for a browser that does not read.
        @app.websocket("/ws/traffic")
        async def traffic_endpoint(websocket: WebSocket):
            await websocket.accept()
            messages: asyncio.Queue[dict] = asyncio.Queue(maxsize=1)
            messages.put_nowait(self._relay.latest())
            self._traffic_connections.add(messages)

            async def send_traffic() -> None:
                while True:
                    await websocket.send_json(await messages.get())

            try:
                async with asyncio.TaskGroup() as tasks:
                    tasks.create_task(send_traffic())
                    while True:
                        await websocket.receive_text()
            except* WebSocketDisconnect:
                pass
            finally:
                self._traffic_connections.discard(messages)

        # A run of the service of Loom, commanded through the flow of Reed.
        @app.get("/simulation")
        def simulation():

            return self._simulation_state()

        @app.post("/simulation/start")
        def start_run(payload: StartRunPayload | None = None):

            rate = payload.rate if payload is not None else None
            if rate is None:
                rate = self._default_rate
            if not rate > 0:
                raise HTTPException(422, "rate must be > 0")
            return self._run("start", rate)

        @app.post("/simulation/pause")
        def pause_run():

            return self._run("pause", 1.0)

        @app.post("/simulation/reset")
        def reset_run():

            return self._run("reset", 1.0)

        @app.post("/intent/add-vertiport")
        def add_vertiport(payload: AddVertiportPayload):

            intent = AddVertiport(
                latitude=payload.latitude,
                longitude=payload.longitude,
            )

            context.dispatch(intent)

            return {
                "status": "ok",
            }

        @app.post("/intent/toggle-restriction")
        def toggle_restriction(payload: ToggleRestrictionPayload):

            intent = ToggleRestriction(
                latitude=payload.latitude,
                longitude=payload.longitude,
            )

            context.dispatch(intent)

            return {
                "status": "ok",
            }

        @app.post("/intent/remove-vertiport")
        def remove_vertiport(payload: RemoveVertiportPayload):

            intent = RemoveVertiport(
                latitude=payload.latitude,
                longitude=payload.longitude,
            )

            context.dispatch(intent)

            return {
                "status": "ok",
            }

        # The built frontend, when a directory is given. Mounted last, so the
        # routes above keep their paths.
        static_dir = os.environ.get(STATIC_VARIABLE)
        if static_dir and Path(static_dir).is_dir():
            app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")

        return app
