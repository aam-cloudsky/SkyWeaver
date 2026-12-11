"""SkyWeaver's computation as a Reed flow.

Sixteen functions, each producing one value type (see `skyweaver.model`).
Reed runs a function when its inputs change and commits what it returns; the
scene the frontend draws is the last value of the chain.

    ConfigPath ─▶ Configuration ─▶ SourceGeoData ─▶ Domain ─▶ HexGrid
                                         │             │
                     Heliports ◀─────────┴─────────────┤
                     CandidateVertiports ◀─────────────┘
    Heliports + HexGrid ─▶ HeliportCells
    CandidateVertiports + HeliportCells + HexGrid ─▶ BaseVertiports
    BaseVertiports + VertiportEdits (fed) + HexGrid ─▶ Vertiports
    HeliportCells + RestrictionToggles (fed) ─▶ RestrictedCells
    HexGrid + RestrictedCells ─▶ AirspaceGraphPack
    AirspaceGraphPack + Vertiports + HexGrid + Configuration ─▶ Routes
    Routes + Vertiports + HexGrid + RestrictedCells ─▶ StraightCorridors
    Domain + Heliports + Vertiports + Routes + HexGrid + StraightCorridors
                                                        ─▶ SceneSnapshot
    StraightCorridors + Configuration (+ LoomSession, sampled) ─▶ LoomSession
    RunCommand (fed) (+ LoomSession, sampled) ─▶ RunState

The last two are the remote control of the service of Loom
(`skyweaver.units.loom.nodes`): `async def` nodes, run by Reed as tasks. With
no address of the service configured they answer at once that Loom is off.

Trigger policies. Reed's default, `ALL_INPUTS_CHANGED`, fires a node again
only when every input changed since its last firing. The nodes that must
react to a single changed input (an edit, a toggle, or what follows from
them) declare `ANY_INPUT_CHANGED`.

Startup feeds `ConfigPath`, an empty `VertiportEdits`, an empty
`RestrictionToggles`, and the first `LoomSession` (off) and `RunState` (none),
which the remote control reads before it has produced any; afterwards the
intent handlers feed new `VertiportEdits` and `RestrictionToggles` values and
the endpoints of a run feed `RunCommand` values.

Waiting for Reed. In Reed 3, `push()` only hands the submission to the
session's own thread and returns; the propagation runs there. SkyWeaver
reads the scene right after each push, so every push goes through
`push_and_wait`, which waits until the work of that push is done and raises
the first error of a node, as `push()` did in Reed 2.
"""

from __future__ import annotations

import threading
import weakref
from pathlib import Path

from reed import Flow, Session, TriggerPolicy

from skyweaver.application.runtime.materialization.scene_materializer import (
    materialize_scene,
)
from skyweaver.model import (
    ConfigPath,
    LoomSession,
    RestrictionToggles,
    RunState,
    VertiportEdits,
)
from skyweaver.units.domain.domain_construction import build_domain
from skyweaver.units.geodata_domain_alignment.alignment import (
    align_heliports,
    align_vertiports,
)
from skyweaver.units.hexgrid.grid_construction import build_grid
from skyweaver.units.loom.corridors import straighten_corridors
from skyweaver.units.loom.nodes import command_loom_run, open_loom_session
from skyweaver.units.restriction.restrictions import (
    locate_heliport_cells,
    restrict_cells,
)
from skyweaver.units.routes.route_computation import (
    build_airspace_graph,
    compute_routes,
)
from skyweaver.units.routes.vertiports import (
    apply_vertiport_edits,
    filter_candidate_vertiports,
)
from skyweaver.units.sources.geodata import load_geodata
from skyweaver.units.yaml_loader.configuration import load_configuration

ANY = TriggerPolicy.ANY_INPUT_CHANGED

# (function, trigger policy), in the order of the chain.
NODES = (
    (load_configuration, None),
    (load_geodata, None),
    (build_domain, None),
    (align_heliports, None),
    (align_vertiports, None),
    (build_grid, None),
    (locate_heliport_cells, None),
    (filter_candidate_vertiports, None),
    (apply_vertiport_edits, ANY),
    (restrict_cells, ANY),
    (build_airspace_graph, ANY),
    (compute_routes, ANY),
    (straighten_corridors, ANY),
    (materialize_scene, ANY),
    (open_loom_session, ANY),
    (command_loom_run, ANY),
)

# The time one call to the service of Loom may take.
LOOM_TIMEOUT = 20.0
NODE_OPTIONS = {
    open_loom_session: {"timeout": LOOM_TIMEOUT},
    command_loom_run: {"timeout": LOOM_TIMEOUT},
}


def build_flow() -> Flow:
    """The flow of the sixteen functions with their trigger policies."""

    flow = Flow()
    for function, policy in NODES:
        options = dict(NODE_OPTIONS.get(function, {}))
        if policy is not None:
            options["trigger_policy"] = policy
        flow.add(function, **options)
    return flow


# The time a push may take before `push_and_wait` gives up. The cold start
# (every node, the geodata loaded from disk) is the longest; it takes about
# half a second on a laptop and a few seconds on a small host.
PUSH_TIMEOUT = 120.0


class _Quiescence:
    """The announcements of a Reed 3 session, kept for `push_and_wait`."""

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._changes: list = []

    def listen(self, change) -> None:
        with self._condition:
            self._changes.append(change)
            self._condition.notify_all()

    def mark(self) -> int:
        with self._condition:
            return len(self._changes)

    def wait(self, start: int, submission: int, timeout: float) -> None:
        def settled() -> bool:
            return any(
                change.kind == "quiescent" and change.submission >= submission
                for change in self._changes[start:]
            )

        with self._condition:
            if not self._condition.wait_for(settled, timeout):
                raise TimeoutError(
                    f"Reed did not finish submission {submission} within {timeout} s"
                )
            changes = self._changes[start:]
            del self._changes[:]  # what is before the mark of the next push is not needed
        for change in changes:
            if change.kind == "quiescent" and change.submission >= submission:
                return
            if change.error is not None:
                raise change.error


_quiescence: "weakref.WeakKeyDictionary[Session, _Quiescence]" = weakref.WeakKeyDictionary()
_quiescence_lock = threading.Lock()


def _quiescence_of(session: Session) -> _Quiescence:
    with _quiescence_lock:
        listener = _quiescence.get(session)
        if listener is None:
            listener = _quiescence[session] = _Quiescence()
            session.on_state_change(listener.listen)
        return listener


def _last_submission(session: Session) -> int:
    for event in reversed(session.trace.events):
        if event.event_type == "submitted":
            return event.submission
    raise RuntimeError("Reed took the push but recorded no submission")


def push_and_wait(session: Session, timeout: float = PUSH_TIMEOUT) -> None:
    """Push what was fed, and return when Reed has finished that work.

    Raises the first error of a node reported meanwhile, `TimeoutError` if
    the work takes longer than `timeout` seconds, and `RuntimeError` if Reed
    refuses the push (the session is closed or its queue is full).

    One caller pushes at a time (`ApplicationRuntime` holds its lock around
    the push), so the last submission in the trace is this one.

    On Reed 2 `push()` is synchronous and raises by itself: it is just called.
    """

    if not hasattr(session, "on_state_change"):
        session.push()
        return
    listener = _quiescence_of(session)  # subscribed before the push: nothing is missed
    start = listener.mark()
    if session.push() is not True:
        raise RuntimeError("Reed refused the push (session closed or queue full)")
    listener.wait(start, _last_submission(session), timeout)


def start_session(config_path: str | Path, flow: Flow | None = None) -> Session:
    """A session fed with the configuration and no user edit, pushed once.

    The caller closes it (`session.close()`, or `with`).
    """

    session = (flow or build_flow()).session(observability="silent")
    try:
        session.feed(ConfigPath(Path(config_path)))
        session.feed(VertiportEdits())
        session.feed(RestrictionToggles())
        session.feed(LoomSession())
        session.feed(RunState())
        push_and_wait(session)
    except BaseException:
        if hasattr(session, "close"):
            session.close()
        raise
    return session
