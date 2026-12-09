from dataclasses import dataclass
from typing import Callable, Optional

from skyweaver.application.dispatching.intent_dispatcher import (
    IntentDispatcher,
)
from skyweaver.application.runtime.application_runtime import (
    ApplicationRuntime,
)
from skyweaver.application.runtime.materialization.scene_materializer import (
    SceneSnapshot,
)
from skyweaver.model.loom import LoomSession, RunState


@dataclass
class ApplicationContext:
    """
    Official operational façade of the application layer.

    Responsibilities:
    - expose the runtime scene boundary;
    - expose intent dispatching;
    - isolate external interfaces from runtime internals.

    External interfaces (server/frontend/CLI/etc.) should communicate
    only through this object.
    """

    runtime: ApplicationRuntime
    dispatcher: Optional[IntentDispatcher] = None

    # ======================================================
    # Runtime Lifecycle Wiring
    # ======================================================

    def set_dispatcher(
        self,
        dispatcher: IntentDispatcher,
    ) -> None:

        self.dispatcher = dispatcher

    # ======================================================
    # Scene Runtime API
    # ======================================================

    def subscribe_scene(
        self,
        callback: Callable[[SceneSnapshot], None],
    ) -> None:

        self.runtime.subscribe(callback)

    def get_scene(self) -> SceneSnapshot:

        return self.runtime.get_scene()

    def get_transport_scene(self) -> dict:

        return self.runtime.get_transport_scene()

    # ======================================================
    # Observation of Reed (read only)
    # ======================================================

    def node_states(self) -> list[dict]:

        return self.runtime.node_states()

    def recent_trace(self, limit: int = 50) -> list[dict]:

        return self.runtime.recent_trace(limit)

    # ======================================================
    # Intent Dispatching
    # ======================================================

    def dispatch(self, intent) -> None:
        """
        Dispatch an application intent through the configured dispatcher.

        Responsibilities:
        - isolate external interfaces from handler resolution;
        - route intents into the application command pipeline;
        - preserve separation between transport and operational logic.
        """

        if self.dispatcher is None:
            raise RuntimeError("Dispatcher was not configured")

        self.dispatcher.dispatch(intent)

    # ======================================================
    # The service of Loom
    # ======================================================

    def configuration(self):

        return self.runtime.configuration()

    def loom_session(self) -> LoomSession:

        return self.runtime.loom_session()

    def subscribe_loom(self, callback: Callable[[LoomSession], None]) -> None:

        self.runtime.subscribe_loom(callback)

    def run_command(self, kind: str, rate: float) -> RunState:

        return self.runtime.run_command(kind, rate)

    def local_frame_to_wgs84(self) -> Callable[[float, float], tuple[float, float]]:

        return self.runtime.local_frame_to_wgs84()

    # ======================================================
    # Life Cycle
    # ======================================================

    def close(self) -> None:
        """Close the runtime and its Reed session. Idempotent."""

        self.runtime.close()

    def __enter__(self) -> "ApplicationContext":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()
