"""The MCP server of SkyWeaver, driven through an MCP client with no assistant.

The proving sequence of the issue: a backend answers, a droneport is added,
the scene read back contains it, and every node of the Reed flow settled.
The server talks to the backend over the network, as any client.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

mcp = pytest.importorskip("mcp", reason="the optional extra 'mcp' is not installed")

import reference_harness as harness  # noqa: E402
from mcp import Client  # noqa: E402

from skyweaver.mcp_server import build_server, summarize_scene  # noqa: E402

TOOLS = {
    "health",
    "get_scene",
    "add_vertiport",
    "remove_vertiport",
    "toggle_restriction",
    "wait_next_scene",
    "node_states",
    "recent_trace",
    "start_local_server",
    "stop_local_server",
    "local_server_log",
}


def expected_summary(step: str) -> dict[str, Any]:
    return summarize_scene(harness.read_reference(step))


async def call(client: Client, tool: str, **arguments: Any) -> Any:
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    if result.structured_content is not None:
        return result.structured_content.get("result", result.structured_content)
    return json.loads(result.content[0].text)


def test_the_proving_sequence_through_the_tools() -> None:
    with harness.served() as host:

        async def sequence() -> None:
            async with Client(build_server(f"http://{host}")) as client:
                listed = {tool.name for tool in (await client.list_tools()).tools}
                assert listed == TOOLS

                assert (await call(client, "health"))["status"] == "ok"
                assert await call(client, "get_scene") == expected_summary("00_startup")

                added = await call(client, "add_vertiport", **harness.VERTIPORT_POINT)
                assert added["response"] == {"status": "ok"}
                assert added["scene"] == expected_summary("01_add_vertiport")
                full = await call(client, "get_scene", full=True)
                assert harness.canonical(full["scene"]) == harness.read_reference("01_add_vertiport")

                nodes = (await call(client, "node_states"))["nodes"]
                assert len(nodes) == 16
                assert all(node["error"] is None for node in nodes)
                # The node of the commands of a run waits for its first command.
                assert {n["node"] for n in nodes if n["state"] != "returned"} == {
                    "command_loom_run"
                }

                events = (await call(client, "recent_trace", limit=30))["events"]
                assert {"submitted", "quiescent"} <= {event["event"] for event in events}

        asyncio.run(sequence())


def test_wait_next_scene_receives_one_update_after_an_intent() -> None:
    with harness.served() as host:

        async def watch() -> dict[str, Any]:
            async with Client(build_server(f"http://{host}")) as client:
                return await call(
                    client,
                    "wait_next_scene",
                    timeout_seconds=3.0,
                    intent="add-vertiport",
                    **harness.VERTIPORT_POINT,
                )

        watched = asyncio.run(watch())
    assert watched["on_connection"] == expected_summary("00_startup")
    assert watched["count_after"] == 1
    assert watched["scenes_after"] == [expected_summary("01_add_vertiport")]


def test_an_intent_needs_a_point() -> None:
    async def bad() -> Any:
        async with Client(build_server("http://127.0.0.1:9")) as client:
            return await client.call_tool("wait_next_scene", {"intent": "add-vertiport"})

    assert asyncio.run(bad()).is_error


def test_start_and_stop_a_local_backend() -> None:
    port = harness._free_port()

    async def lifecycle() -> None:
        async with Client(build_server("http://127.0.0.1:9")) as client:
            started = await call(client, "start_local_server", port=port, timeout_seconds=240)
            assert started["started"] is True
            assert started["url"] == f"http://127.0.0.1:{port}"
            assert (await call(client, "health"))["status"] == "ok"
            assert await call(client, "get_scene") == expected_summary("00_startup")
            stopped = await call(client, "stop_local_server")
            assert stopped["stopped"] is True
            again = await call(client, "stop_local_server")
            assert again["stopped"] is False

    asyncio.run(lifecycle())


def test_no_backend_gives_a_clear_error() -> None:
    async def unreachable() -> list[Any]:
        async with Client(build_server("http://127.0.0.1:9")) as client:
            return [
                await client.call_tool("health", {}),
                await client.call_tool("wait_next_scene", {"timeout_seconds": 0.1}),
            ]

    for result in asyncio.run(unreachable()):
        assert result.is_error
        assert "start_local_server" in result.content[0].text
