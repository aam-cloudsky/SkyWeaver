"""The session and the run of the service of Loom, as values of the flow.

SkyWeaver does not import Loom: it is a client of its service. These values
hold what the remote control knows: which session is open, where its stream
is, and what the service answered to the last command.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Literal

LoomStatus = Literal["off", "unreachable", "refused", "ready"]
RunCommandKind = Literal["start", "pause", "reset"]
RunStatus = Literal["none", "ok", "refused", "unreachable"]


@dataclass(frozen=True)
class LoomSession:
    """The session of Loom that holds the present corridors.

    `off`: no address of the service is configured. `unreachable`: the service
    did not answer. `refused`: it answered and did not accept the network.
    `ready`: `session` is open at `url`, with its frames at `stream`.
    """

    status: LoomStatus = "off"
    url: str = ""
    session: str = ""
    stream: str = ""
    corridors: int = 0
    detail: str = ""


@dataclass(frozen=True)
class RunCommand:
    """A command of a run, fed by an endpoint. `number` tells two equal ones apart."""

    kind: RunCommandKind
    rate: float = 1.0
    number: int = 0

    def __post_init__(self) -> None:
        if self.kind not in ("start", "pause", "reset"):
            raise ValueError(f"unknown run command: {self.kind!r}")
        if not self.rate > 0.0:
            raise ValueError(f"rate must be > 0, got {self.rate!r}")


@dataclass(frozen=True)
class RunState:
    """What the service answered to the last command.

    `none`: no command was sent yet, or there is no session. `ok`: `state` is
    the state of the session. `refused`: the service did not accept the
    command (`detail` says why). `unreachable`: it did not answer.
    """

    status: RunStatus = "none"
    session: str = ""
    command: int = 0
    state: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    detail: str = ""
