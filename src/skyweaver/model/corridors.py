"""Straight corridors: the geometry the service of Loom flies."""

from __future__ import annotations

from dataclasses import dataclass

from shapely.geometry import Point


@dataclass(frozen=True)
class StraightCorridor:
    """A straight segment between two droneports, in the local frame (meters).

    `a` and `b` are positions in `StraightCorridors.droneports`.
    `crosses_restricted` says that the segment passes over a restricted cell.
    Such a corridor is still listed and flown: the rule that forbids it is not
    decided yet.
    """

    a: int
    b: int
    start: Point
    end: Point
    crosses_restricted: bool = False

    @property
    def length(self) -> float:
        return float(self.start.distance(self.end))


@dataclass(frozen=True)
class StraightCorridors:
    """One straight corridor for each route, between the droneports it joins."""

    droneports: tuple[Point, ...] = ()
    corridors: tuple[StraightCorridor, ...] = ()
