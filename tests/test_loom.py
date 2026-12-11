"""FF2: SkyWeaver as a client of the service of Loom.

A stand-in of the service (`fake_loom.py`) answers its protocol, so these
tests need no Loom. `test_with_the_real_service_of_loom` runs against a real
service when SKYWEAVER_TEST_LOOM_URL gives its address.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path
from types import MappingProxyType

import pytest
from fastapi.testclient import TestClient

import reference_harness as harness
from fake_loom import FakeLoom
from skyweaver import model
from skyweaver.flow import start_session
from skyweaver.model.configuration import Configuration
from skyweaver.units.loom.description import network_description
from skyweaver.units.loom.parameters import (
    URL_VARIABLE,
    LoomConfigurationError,
    LoomParameters,
)


def configuration(loom: object) -> Configuration:
    return Configuration(fields=MappingProxyType({"loom": loom}), config_dir=Path.cwd())


@pytest.fixture
def loom(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeLoom]:
    """A stand-in of the service on a local port, with SkyWeaver pointed at it."""

    fake = FakeLoom()
    with harness.served(fake.app) as address:
        monkeypatch.setenv(URL_VARIABLE, f"http://{address}")
        yield fake


def wait_for(condition, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = condition()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError("the condition did not hold in time")


# Straight corridors ---------------------------------------------------------


def test_one_straight_corridor_for_each_route_between_two_droneports() -> None:
    """Written before the run: 17 droneports and 16 routes give 16 corridors,
    of lengths between 1.5 km and 11 km."""

    with start_session(harness.CONFIG_PATH) as session:
        snapshot = session.snapshot()
        corridors = snapshot[model.StraightCorridors]
        droneports = snapshot[model.Vertiports].points
        assert corridors.droneports == droneports
        assert len(droneports) == 17 and len(corridors.corridors) == 16
        pairs = set()
        for corridor in corridors.corridors:
            assert corridor.start == droneports[corridor.a]
            assert corridor.end == droneports[corridor.b]
            assert corridor.a != corridor.b
            assert 1_500.0 <= corridor.length <= 11_000.0
            assert not corridor.crosses_restricted
            pairs.add(frozenset((corridor.a, corridor.b)))
        assert len(pairs) == 16


def test_a_corridor_over_a_restricted_cell_is_listed() -> None:
    """The reference restriction is the middle cell of route 0, between the
    droneports 16 and 1; the straight corridor between them passes over it."""

    for name, crossing in (("00_startup", 0), ("03_toggle_restriction", 1)):
        layer = harness.read_reference(name)["layers"][3]
        assert layer["id"] == "corridors"
        flagged = [
            f["properties"]
            for f in layer["geojson"]["features"]
            if f["properties"]["crosses_restricted"]
        ]
        assert len(flagged) == crossing, name


def test_the_scene_gains_only_the_layer_of_corridors() -> None:
    scene = harness.read_reference("00_startup")
    assert [layer["id"] for layer in scene["layers"]] == [
        "heliports",
        "vertiports",
        "routes",
        "corridors",
    ]
    feature = scene["layers"][3]["geojson"]["features"][0]
    assert set(feature["properties"]) == {
        "corridor_id",
        "a",
        "b",
        "length_m",
        "crosses_restricted",
    }
    assert len(feature["geometry"]["coordinates"]) == 2
    # The ends of a corridor are droneports of the scene.
    droneports = [
        tuple(f["geometry"]["coordinates"])
        for f in scene["layers"][1]["geojson"]["features"]
    ]
    for end, index in zip(
        feature["geometry"]["coordinates"],
        (feature["properties"]["a"], feature["properties"]["b"]),
        strict=True,
    ):
        assert tuple(end) == pytest.approx(droneports[index], abs=1e-7)


# Configuration and description ----------------------------------------------


def test_loom_is_off_without_an_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(URL_VARIABLE, raising=False)
    assert not LoomParameters.from_configuration(configuration(None)).enabled
    assert not LoomParameters.from_configuration(configuration({"fleet": 2})).enabled
    with_url = LoomParameters.from_configuration(configuration({"url": "http://x:1/"}))
    assert with_url.enabled and with_url.url == "http://x:1"
    monkeypatch.setenv(URL_VARIABLE, "http://loom:8100")
    assert LoomParameters.from_configuration(configuration(None)).url == "http://loom:8100"


@pytest.mark.parametrize(
    ("section", "named"),
    [
        ({"speed": 1}, "loom.speed"),
        ({"fleet": -1}, "loom.fleet"),
        ({"fleet": 1.5}, "loom.fleet"),
        ({"rate": 0}, "loom.rate"),
        ({"both_ends": "yes"}, "loom.both_ends"),
        ({"demand_interval": -5}, "loom.demand_interval"),
        ({"lane": {"colour": 1}}, "loom.lane.colour"),
        ({"lane": {"width": "wide"}}, "loom.lane.width"),
        ({"aircraft": []}, "loom.aircraft"),
    ],
)
def test_a_wrong_entry_of_the_section_is_named(section: dict, named: str) -> None:
    with pytest.raises(LoomConfigurationError, match=named.replace(".", r"\.")):
        LoomParameters.from_configuration(configuration(section))


def test_the_description_holds_the_network_in_the_local_frame() -> None:
    with start_session(harness.CONFIG_PATH) as session:
        corridors = session.snapshot()[model.StraightCorridors]
    parameters = LoomParameters.from_configuration(
        configuration({"fleet": 2, "demand_interval": 120.0, "lane": {"reserve": 0.4}})
    )
    document = network_description(corridors, parameters)
    assert document["version"] == 1
    assert set(document["droneports"]) == {f"D{i}" for i in range(17)}
    first = corridors.corridors[0]
    assert document["droneports"][f"D{first.a}"] == [first.start.x, first.start.y]
    assert len(document["corridors"]) == 16
    entry = document["corridors"][0]
    assert entry["between"] == [f"D{first.a}", f"D{first.b}"]
    assert entry["fleet"] == {f"D{first.a}": 2, f"D{first.b}": 2}
    assert entry["reserve"] == 0.4 and entry["width"] == 10.0
    assert document["demand"] == {"interval": 120.0}
    one_end = network_description(
        corridors, LoomParameters.from_configuration(configuration({"both_ends": False}))
    )
    assert one_end["corridors"][0]["fleet"] == {f"D{first.a}": 1, f"D{first.b}": 0}


# The remote control ---------------------------------------------------------


def test_without_an_address_loom_is_off_and_no_command_is_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(URL_VARIABLE, raising=False)
    with TestClient(harness.build_app()) as client:
        state = client.get("/simulation").json()
        assert state["loom"] == "off" and state["run"] == {}
        answer = client.post("/simulation/start", json={"rate": 2.0})
        assert answer.status_code == 503
        assert harness.canonical(client.get("/scene").json()) == harness.read_reference(
            "00_startup"
        )


def test_a_session_is_opened_at_start_and_replaced_when_the_corridors_change(
    loom: FakeLoom,
) -> None:
    with TestClient(harness.build_app()) as client:
        assert loom.open_sessions == ["s1"]
        assert len(loom.descriptions["s1"]["corridors"]) == 16
        state = client.get("/simulation").json()
        assert state["loom"] == "ready" and state["session"] == "s1"
        assert state["corridors"] == 16

        added = client.post("/intent/add-vertiport", json=harness.VERTIPORT_POINT)
        assert added.status_code == 200
        # The old session is closed and a new one holds the new network.
        assert loom.open_sessions == ["s2"] and loom.closed == ["s1"]
        assert len(loom.descriptions["s2"]["corridors"]) == 17
        assert client.get("/simulation").json()["session"] == "s2"
    # Closing SkyWeaver leaves no session open in the service.
    assert loom.open_sessions == []


def test_start_pause_and_reset_go_through_the_flow(loom: FakeLoom) -> None:
    with TestClient(harness.build_app()) as client:
        started = client.post("/simulation/start", json={"rate": 3.0})
        assert started.status_code == 200
        assert started.json()["run"]["mode"] == "running"
        assert started.json()["run"]["rate_asked"] == 3.0
        assert client.post("/simulation/pause").json()["run"]["mode"] == "paused"
        # No rate given: the rate of the configuration.
        assert client.post("/simulation/start").json()["run"]["rate_asked"] == 5.0
        assert client.post("/simulation/reset").json()["run"]["mode"] == "idle"
        assert [(s, kind) for s, kind, _ in loom.commands] == [
            ("s1", "start"),
            ("s1", "pause"),
            ("s1", "start"),
            ("s1", "reset"),
        ]
        assert loom.commands[0][2] == {"rate": 3.0}
        assert client.post("/simulation/start", json={"rate": 0}).status_code == 422

        nodes = {n["node"]: n for n in client.get("/reed/nodes").json()["nodes"]}
        assert nodes["command_loom_run"]["state"] == "returned"
        assert nodes["open_loom_session"]["state"] == "returned"


def test_a_command_loom_refuses_answers_409(loom: FakeLoom) -> None:
    with TestClient(harness.build_app()) as client:
        loom.refuse_commands = True
        answer = client.post("/simulation/pause")
        assert answer.status_code == 409 and "cannot pause" in answer.json()["detail"]


def test_an_unreachable_service_leaves_the_scene_untouched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(URL_VARIABLE, f"http://127.0.0.1:{harness._free_port()}")
    with TestClient(harness.build_app()) as client:
        state = client.get("/simulation").json()
        assert state["loom"] == "unreachable" and state["detail"]
        assert client.post("/simulation/start").status_code == 503
        assert harness.canonical(client.get("/scene").json()) == harness.read_reference(
            "00_startup"
        )
        assert client.post(
            "/intent/add-vertiport", json=harness.VERTIPORT_POINT
        ).status_code == 200
        assert harness.canonical(client.get("/scene").json()) == harness.read_reference(
            "01_add_vertiport"
        )


def test_a_refused_network_is_reported(loom: FakeLoom) -> None:
    loom.refuse_description = "corridors[0].width"
    with TestClient(harness.build_app()) as client:
        state = client.get("/simulation").json()
        assert state["loom"] == "refused"
        assert "corridors[0].width" in state["detail"]


# The relay ------------------------------------------------------------------


def test_the_relay_projects_frames_and_sends_the_state(loom: FakeLoom) -> None:
    """A point of the local frame at a droneport comes back at the longitude
    and latitude of that droneport, within 1 m (about 1e-5 degrees)."""

    with TestClient(harness.build_app()) as client:
        scene = client.get("/scene").json()
        droneport = scene["layers"][1]["geojson"]["features"][0]["geometry"]["coordinates"]
        local = loom.descriptions["s1"]["droneports"]["D0"]
        with client.websocket_connect("/ws/traffic") as traffic:
            first = traffic.receive_json()
            assert first["type"] == "traffic" and first["loom"] == "ready"
            wait_for(lambda: loom.periods)
            client.post("/simulation/start", json={"rate": 4.0})
            loom.push_frame(
                "s1",
                [{"id": "D0>D3#1", "x": local[0], "y": local[1], "z": 0.0, "state": "loaded"}],
                time=7.0,
            )
            for _ in range(100):
                message = traffic.receive_json()
                if message["aircraft"] and message["run"].get("mode") == "running":
                    break
            assert message["session"] == "s1" and message["time"] == 7.0
            aircraft = message["aircraft"][0]
            assert aircraft["id"] == "D0>D3#1" and aircraft["state"] == "loaded"
            assert aircraft["lon"] == pytest.approx(droneport[0], abs=1e-5)
            assert aircraft["lat"] == pytest.approx(droneport[1], abs=1e-5)
            assert message["run"]["rate_asked"] == 4.0
            assert set(message["run"]) == {
                "mode",
                "time",
                "rate_asked",
                "rate_reached",
                "packages",
                "aircraft",
                "collisions",
                "droneports",
            }
        # At rate 4 the relay asks for a frame about every half simulated
        # second: eight decision intervals.
        assert wait_for(lambda: any(abs(p - 8 / 15) < 1e-9 for p in loom.periods))


def test_a_new_session_replaces_the_stream(loom: FakeLoom) -> None:
    with TestClient(harness.build_app()) as client:
        with client.websocket_connect("/ws/traffic") as traffic:
            # The first message may come before the session opens (session "").
            for _ in range(100):
                if traffic.receive_json()["session"] == "s1":
                    break
            else:
                raise AssertionError("the first session never reached the browser")
            client.post("/intent/add-vertiport", json=harness.VERTIPORT_POINT)
            for _ in range(100):
                message = traffic.receive_json()
                if message["session"] == "s2":
                    break
            assert message["session"] == "s2" and message["corridors"] == 17
            assert message["aircraft"] == []


def test_a_browser_that_does_not_read_does_not_stop_another(loom: FakeLoom) -> None:
    with TestClient(harness.build_app()) as client:
        with (
            client.websocket_connect("/ws/traffic") as idle,
            client.websocket_connect("/ws/traffic") as reading,
        ):
            assert reading.receive_json()["type"] == "traffic"
            wait_for(lambda: loom.periods)
            for step in range(1, 40):
                loom.push_frame("s1", [], time=float(step))
            for _ in range(200):
                if reading.receive_json()["time"] == 39.0:
                    break
            else:
                raise AssertionError("the reading browser did not get the last frame")
            assert idle.receive_json()["type"] == "traffic"


# The two services together ---------------------------------------------------


@pytest.mark.skipif(
    not os.environ.get("SKYWEAVER_TEST_LOOM_URL"),
    reason="set SKYWEAVER_TEST_LOOM_URL to the address of a running service of Loom",
)
def test_with_the_real_service_of_loom(monkeypatch: pytest.MonkeyPatch) -> None:
    """Written before the run: the real service accepts the network of the
    scene; after start at rate 5 the simulated time passes 5 s within 20 s;
    every aircraft lies within 20 m of a straight corridor of the scene."""

    from shapely.geometry import LineString, Point

    monkeypatch.setenv(URL_VARIABLE, os.environ["SKYWEAVER_TEST_LOOM_URL"])
    with TestClient(harness.build_app()) as client:
        state = client.get("/simulation").json()
        assert state["loom"] == "ready" and state["corridors"] == 16
        scene = client.get("/scene").json()
        corridors = [
            LineString(f["geometry"]["coordinates"])
            for f in scene["layers"][3]["geojson"]["features"]
        ]
        with client.websocket_connect("/ws/traffic") as traffic:
            traffic.receive_json()
            assert client.post("/simulation/start", json={"rate": 5.0}).status_code == 200
            deadline = time.monotonic() + 20.0
            seen = 0
            while time.monotonic() < deadline:
                message = traffic.receive_json()
                for aircraft in message["aircraft"]:
                    seen += 1
                    point = Point(aircraft["lon"], aircraft["lat"])
                    # One degree is about 1e5 m here: 20 m is 2e-4 degrees.
                    assert min(c.distance(point) for c in corridors) < 2e-4
                if message["time"] > 5.0 and seen:
                    break
            assert message["time"] > 5.0 and seen > 0
            assert message["run"]["packages"]["released"] > 0
        assert client.post("/simulation/pause").json()["run"]["mode"] == "paused"
        assert client.post("/simulation/reset").json()["run"]["time"] == 0.0

        # A droneport added by latitude and longitude changes the network, and
        # the next run flies it: the new droneport is D17.
        before = client.get("/simulation").json()["session"]
        added = client.post("/intent/add-vertiport", json=harness.VERTIPORT_POINT)
        assert added.status_code == 200
        state = client.get("/simulation").json()
        assert state["loom"] == "ready" and state["corridors"] == 17
        assert state["session"] != before
        with client.websocket_connect("/ws/traffic") as traffic:
            assert client.post("/simulation/start", json={"rate": 5.0}).status_code == 200
            deadline = time.monotonic() + 20.0
            flying: set[str] = set()
            while time.monotonic() < deadline and not any("D17" in i for i in flying):
                flying |= {a["id"] for a in traffic.receive_json()["aircraft"]}
            assert any("D17" in identifier for identifier in flying), sorted(flying)


def test_the_frame_period_follows_the_rate_reached_when_the_run_is_slower() -> None:
    from skyweaver.api.loom_relay import SHORTEST_PERIOD, frame_period

    # Rate reached equal to the rate asked: eight frames for each real second.
    assert frame_period(20.0, 20.0) == pytest.approx(2.5, abs=SHORTEST_PERIOD)
    # A run asked at 20 that reaches 2: the frames follow the rate reached.
    slow = frame_period(20.0, 2.0)
    assert slow == pytest.approx(0.25, abs=SHORTEST_PERIOD)
    assert slow / 2.0 < 0.2  # real seconds between two frames
    # No rate reached yet: the shortest period, whatever the rate asked.
    assert frame_period(1000.0) == frame_period(1000.0, 0.0) == 2 * SHORTEST_PERIOD
    # Never closer than one decision interval, and a whole number of them.
    assert frame_period(1.0, 0.1) == SHORTEST_PERIOD
    assert frame_period(20.0, 2.03) == frame_period(20.0, 1.97)
    assert frame_period(0.0) == 1.0
