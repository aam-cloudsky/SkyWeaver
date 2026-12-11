"""Straight corridors, derived from the routes.

Which pairs of droneports get a corridor stays with the routing. Only the
geometry changes: the path over the hexagons becomes the straight segment
between the two droneports, which is what Loom flies.
"""

from __future__ import annotations

import math

from shapely.geometry import Point

from skyweaver.model.cells import RestrictedCells
from skyweaver.model.corridors import StraightCorridor, StraightCorridors
from skyweaver.model.routes import Routes
from skyweaver.model.sites import Vertiports
from skyweaver.units.hexgrid.structure.hexgrid import HexGrid

# The segment is sampled at this fraction of the shortest corridor step that
# can skip a cell: a quarter of the distance between two cell centers.
SAMPLES_PER_CELL = 4


def _crosses(
    grid: HexGrid, restricted: RestrictedCells, start: Point, end: Point, step: float
) -> bool:
    if not restricted.coords:
        return False
    length = start.distance(end)
    samples = max(2, math.ceil(length / step) + 1)
    for index in range(samples):
        share = index / (samples - 1)
        point = Point(
            start.x + (end.x - start.x) * share, start.y + (end.y - start.y) * share
        )
        cell = grid.get_cell_from_cartesian(point)
        if cell is not None and cell.coord in restricted.coords:
            return True
    return False


def straighten_corridors(
    routes: Routes,
    vertiports: Vertiports,
    grid: HexGrid,
    restricted: RestrictedCells,
) -> StraightCorridors:
    """One straight corridor for each route, between the droneports it joins.

    A route whose two ends are in the same cell gives no corridor, and two
    routes between the same pair of droneports give one.
    """

    droneports = tuple(vertiports.points)
    by_cell: dict[object, int] = {}
    for index, point in enumerate(droneports):
        cell = grid.get_cell_from_cartesian(point)
        if cell is not None:
            by_cell.setdefault(cell, index)

    centers = [grid.cartesian_cell_center(cell) for cell in list(by_cell)[:2]]
    spacing = min(
        (
            path_step
            for path in routes.routes_graph.paths
            if len(path) >= 2
            for path_step in [
                grid.cartesian_cell_center(path[0]).distance(
                    grid.cartesian_cell_center(path[1])
                )
            ]
            if path_step > 0.0
        ),
        default=centers[0].distance(centers[1]) if len(centers) == 2 else 1.0,
    )
    step = spacing / SAMPLES_PER_CELL

    seen: set[frozenset[int]] = set()
    corridors: list[StraightCorridor] = []
    for path in routes.routes_graph.paths:
        if len(path) < 2:
            continue
        a = by_cell.get(path[0])
        b = by_cell.get(path[-1])
        if a is None or b is None or a == b:
            continue
        pair = frozenset((a, b))
        if pair in seen:
            continue
        seen.add(pair)
        start, end = droneports[a], droneports[b]
        corridors.append(
            StraightCorridor(
                a=a,
                b=b,
                start=start,
                end=end,
                crosses_restricted=_crosses(grid, restricted, start, end, step),
            )
        )
    return StraightCorridors(droneports=droneports, corridors=tuple(corridors))
