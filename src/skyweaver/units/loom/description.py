"""The description of the network sent to the service of Loom.

The format is the one of the service (version 1): droneports with points in
meters, two-way corridors with their lane values and their fleet, and the
interval of the toy demand. The points are those of the local frame of the
domain, which is already in meters: Loom receives no geography.
"""

from __future__ import annotations

from typing import Any

from skyweaver.model.corridors import StraightCorridors
from skyweaver.units.loom.parameters import LoomParameters

PROTOCOL_VERSION = 1


def droneport_name(index: int) -> str:
    """The name of the droneport at `index` of the list of the scene."""

    return f"D{index}"


def network_description(
    corridors: StraightCorridors, parameters: LoomParameters
) -> dict[str, Any]:
    """The document `POST /sessions` receives. Only droneports of a corridor are sent."""

    used = sorted({end for c in corridors.corridors for end in (c.a, c.b)})
    lane = parameters.lane
    return {
        "version": PROTOCOL_VERSION,
        "aircraft": dict(parameters.aircraft),
        "droneports": {
            droneport_name(index): [
                float(corridors.droneports[index].x),
                float(corridors.droneports[index].y),
            ]
            for index in used
        },
        "corridors": [
            {
                "between": [droneport_name(c.a), droneport_name(c.b)],
                "width": lane["width"],
                "min_speed": lane["min_speed"],
                "reserve": lane["reserve"],
                "operating_speed": lane["operating_speed"],
                "fleet": {
                    droneport_name(c.a): parameters.fleet,
                    droneport_name(c.b): parameters.fleet if parameters.both_ends else 0,
                },
            }
            for c in corridors.corridors
        ],
        "demand": {"interval": parameters.demand_interval},
    }
