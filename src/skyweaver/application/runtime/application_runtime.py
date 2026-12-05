import threading
from pathlib import Path
from typing import Callable, Optional

from reed import Session

from skyweaver.application.runtime.materialization.scene_materializer import (
    SceneMaterializer,
    SceneSnapshot,
)
from skyweaver.flow import NODES, push_and_wait, start_session


class ApplicationRuntime:
    """
    Live operational runtime boundary, on top of a Reed session.

    Responsibilities:
    - own the Reed session of SkyWeaver's flow (`skyweaver.flow`);
    - apply each change as one transaction (read the snapshot, compute the
      value to feed, feed, push, read the scene);
    - keep the current scene and notify subscribers when it changes.

    Threads: one lock serializes every use of the session. The startup runs
    on the constructing thread; each intent runs on the thread that calls
    `transact` (a FastAPI worker thread for the HTTP endpoints). Two intents
    therefore never interleave a snapshot read and a feed. With Reed 3 the
    propagation itself runs on the session's own thread; `transact` waits
    for it (`push_and_wait`) while it holds the lock, then calls the
    subscribers on its own thread, as before.

    Life cycle: the runtime owns its session and must be closed (`close()`,
    or `with ApplicationRuntime(...) as runtime:`); closing ends the threads
    of Reed. The server closes it when the application shuts down.

    Runtime pipeline:
        transact(update)
            ↓
        update(snapshot) → value to feed (or None: rejected, nothing runs)
            ↓
        Session.feed(value), push_and_wait(Session)
            ↓
        SceneSnapshot (the `materialize_scene` node)
            ↓
        Subscribers
    """

    def __init__(
        self,
        config_path: str,
    ):

        self._lock = threading.Lock()
        self._materializer = SceneMaterializer()
        self._callbacks: list[Callable[[SceneSnapshot], None]] = []

        with self._lock:
            self._session: Session = start_session(Path(config_path))
            self._closed = False
            self._scene: SceneSnapshot = self._session.snapshot()[SceneSnapshot]

    # ======================================================
    # Public API
    # ======================================================

    def get_scene(self) -> SceneSnapshot:
        return self._scene

    def get_transport_scene(self) -> dict:

        return self._materializer.serialize_scene_to_dict(self._scene)

    @property
    def trace(self):
        """Reed's execution trace of the session (bounded ring buffer)."""

        return self._session.trace

    def node_states(self) -> list[dict]:
        """The state of every node of the flow, in the order of the chain.

        Read only: Reed 3 keeps, for each node, its state (idle, running,
        waiting, returned, failed, cancelled), the revision of its last
        committed value, the submission that made its last transition and
        the error of its last call if it failed.
        """

        with self._lock:
            records = [self._session.state(function) for function, _ in NODES]
        return [
            {
                "node": record.node.__name__,
                "state": record.state.value,
                "revision": record.revision,
                "submission": record.submission,
                "error": None
                if record.error is None
                else f"{type(record.error).__name__}: {record.error}",
            }
            for record in records
        ]

    def recent_trace(self, limit: int = 50) -> list[dict]:
        """The last `limit` events of Reed's execution trace, oldest first."""

        events = self._session.trace.events[-limit:] if limit > 0 else ()
        return [
            {
                "event": event.event_type,
                "node": event.node_id.rsplit(".", 1)[-1] or None,
                "submission": event.submission,
                "detail": event.detail,
                "timestamp": event.timestamp,
            }
            for event in events
        ]

    def snapshot(self):
        """The current values of the flow (a Reed snapshot, read only)."""

        with self._lock:
            return self._session.snapshot()

    def transact(self, update: Callable[[object], Optional[object]]) -> bool:
        """
        Apply one change atomically.

        `update` receives the current snapshot and returns the value to
        feed, or `None` to change nothing. Returns whether a value was fed.
        Subscribers are notified once, with the final scene, when the scene
        changed.
        """

        with self._lock:
            if self._closed:
                raise RuntimeError("the runtime is closed")
            value = update(self._session.snapshot())
            if value is None:
                return False

            self._session.feed(value)
            push_and_wait(self._session)

            scene = self._session.snapshot()[SceneSnapshot]
            if scene is not self._scene:
                self._scene = scene
                for callback in list(self._callbacks):
                    callback(scene)

            return True

    def subscribe(
        self,
        callback: Callable[[SceneSnapshot], None],
    ) -> None:

        self._callbacks.append(callback)

        callback(self._scene)

    def close(self) -> None:
        """Close the Reed session (its threads end). Idempotent."""

        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._callbacks.clear()
            close = getattr(self._session, "close", None)  # Reed 2 sessions have none
            if close is not None:
                close()

    def __enter__(self) -> "ApplicationRuntime":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()
