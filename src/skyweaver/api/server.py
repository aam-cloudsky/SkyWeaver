import asyncio
import logging
from concurrent.futures import Future
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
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

    @staticmethod
    def _report_publication_failure(publication: Future[None]) -> None:
        if publication.cancelled():
            return
        error = publication.exception()
        if error is not None:
            logger.error("Could not publish the SkyWeaver scene", exc_info=error)

    def create_app(self, context):
        self._context = context

        @asynccontextmanager
        async def lifespan(app: FastAPI):
            self._event_loop = asyncio.get_running_loop()
            self._scene = self._published_scene = context.get_transport_scene()
            try:
                context.subscribe_scene(self._on_scene_update)
                yield
            finally:
                # Closing also removes the subscriber and joins Reed's threads.
                await asyncio.to_thread(context.close)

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

        return app
