"""Read-only observation of the Reed session through the HTTP API.

`GET /reed/nodes` returns the state of every node of the flow, as Reed 3
keeps it; `GET /reed/trace` returns the last events of the execution trace.
Both only read: they never change the scene.
"""

from __future__ import annotations

import pytest
import reference_harness as harness
from fastapi.testclient import TestClient

from skyweaver.flow import NODES

NODE_NAMES = [function.__name__ for function, _ in NODES]


@pytest.fixture(scope="module")
def client():
    with TestClient(harness.build_app()) as client:
        yield client


def nodes(client: TestClient) -> dict[str, dict]:
    response = client.get("/reed/nodes")
    assert response.status_code == 200
    listed = response.json()["nodes"]
    assert [node["node"] for node in listed] == NODE_NAMES
    return {node["node"]: node for node in listed}


def test_after_startup_every_node_returned_once() -> None:
    with TestClient(harness.build_app()) as client:
        states = nodes(client)
    for name, node in states.items():
        assert node["error"] is None, name
        if name == "command_loom_run":
            # It fires only when an endpoint of a run feeds a command.
            assert node["state"] == "idle", name
            continue
        assert node["state"] == "returned", name
        assert node["revision"] is not None, name


def test_an_intent_advances_only_the_nodes_it_reaches(client: TestClient) -> None:
    before = nodes(client)
    response = client.post("/intent/add-vertiport", json=harness.VERTIPORT_POINT)
    assert response.status_code == 200
    after = nodes(client)
    moved = {name for name in NODE_NAMES if after[name]["submission"] != before[name]["submission"]}
    assert moved == {
        "apply_vertiport_edits",
        "compute_routes",
        "straighten_corridors",
        "materialize_scene",
        "open_loom_session",
    }
    assert all(
        node["state"] == "returned"
        for name, node in after.items()
        if name != "command_loom_run"
    )


def test_trace_reports_the_last_events_oldest_first(client: TestClient) -> None:
    response = client.get("/reed/trace", params={"limit": 20})
    assert response.status_code == 200
    events = response.json()["events"]
    assert 0 < len(events) <= 20
    assert [e["timestamp"] for e in events] == sorted(e["timestamp"] for e in events)
    kinds = {e["event"] for e in events}
    assert {"submitted", "quiescent"} <= kinds
    assert {"node_started", "node_finished"} <= kinds


@pytest.mark.parametrize("limit", [0, 1001, "x"])
def test_trace_rejects_a_bad_limit(client: TestClient, limit) -> None:
    assert client.get("/reed/trace", params={"limit": limit}).status_code == 422


def test_observation_does_not_change_the_scene(client: TestClient) -> None:
    scene = client.get("/scene").json()
    nodes(client)
    client.get("/reed/trace")
    assert client.get("/scene").json() == scene
