"""The remote control of the service of Loom: two asynchronous nodes of the flow.

`open_loom_session` keeps one session of Loom in step with the corridors of
the scene. `command_loom_run` sends the commands of a run. Both are
`async def`: Reed runs them as tasks and keeps answering meanwhile.

Neither raises when the service is off, down or refuses: the value says so.
The scene and the edits never depend on Loom.
"""

from __future__ import annotations

import contextlib
from types import MappingProxyType
from typing import Annotated

from reed import Sampled

from skyweaver.model.configuration import Configuration
from skyweaver.model.corridors import StraightCorridors
from skyweaver.model.loom import LoomSession, RunCommand, RunState
from skyweaver.units.loom import client
from skyweaver.units.loom.description import network_description
from skyweaver.units.loom.parameters import LoomParameters


async def open_loom_session(
    corridors: StraightCorridors,
    configuration: Configuration,
    previous: Annotated[LoomSession, Sampled],
) -> LoomSession:
    """Open a session with the present corridors and close the previous one."""

    parameters = LoomParameters.from_configuration(configuration)
    if not parameters.enabled:
        return LoomSession(status="off")

    if previous.status == "ready":
        # The old session is of no use: a failure to close it changes nothing.
        with contextlib.suppress(client.LoomUnreachable, client.LoomRefused):
            await client.close_session(previous.url, previous.session)

    if not corridors.corridors:
        return LoomSession(
            status="refused", url=parameters.url, detail="the scene has no corridor"
        )
    try:
        answer = await client.open_session(
            parameters.url, network_description(corridors, parameters)
        )
    except client.LoomUnreachable as error:
        return LoomSession(status="unreachable", url=parameters.url, detail=str(error))
    except client.LoomRefused as error:
        return LoomSession(status="refused", url=parameters.url, detail=error.detail)
    return LoomSession(
        status="ready",
        url=parameters.url,
        session=str(answer["session"]),
        stream=str(answer["stream"]),
        corridors=len(corridors.corridors),
    )


async def command_loom_run(
    command: RunCommand,
    session: Annotated[LoomSession, Sampled],
) -> RunState:
    """Send one command of a run to the present session."""

    if session.status != "ready":
        return RunState(
            status="none",
            command=command.number,
            detail=session.detail or f"Loom is {session.status}",
        )
    try:
        state = await client.command(
            session.url, session.session, command.kind, command.rate
        )
    except client.LoomUnreachable as error:
        return RunState(
            status="unreachable",
            session=session.session,
            command=command.number,
            detail=str(error),
        )
    except client.LoomRefused as error:
        return RunState(
            status="refused",
            session=session.session,
            command=command.number,
            detail=error.detail,
        )
    return RunState(
        status="ok",
        session=session.session,
        command=command.number,
        state=MappingProxyType(state),
    )
