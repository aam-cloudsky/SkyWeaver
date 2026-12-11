"""The section `loom` of the configuration.

    loom:
      url: "http://127.0.0.1:8100"     # or the variable SKYWEAVER_LOOM_URL
      rate: 5.0
      lane: {width: 10.0, min_speed: 5.0, reserve: 0.2, operating_speed: 15.0}
      fleet: 1
      both_ends: true
      demand_interval: 600.0
      aircraft: {radius: 2.08, v_max: 20.0, a_max: 5.66, b_max: 5.66, j_max: 20.0, t_react: 1.0}

With no address, in the file or in the environment, Loom is off and SkyWeaver
works as before. `fleet` is the number of aircraft at each end of each
corridor; with `both_ends: false` only the first droneport of each corridor has
aircraft, which halves the traffic. The lane values, the fleet and the demand are placeholders of
a demonstration: they are not study values.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from skyweaver.model.configuration import Configuration

URL_VARIABLE = "SKYWEAVER_LOOM_URL"

# g tan(30 deg), the acceleration limit of the reference aircraft of Loom.
_A_MAX = 5.6618720173484425

DEFAULT_LANE: Mapping[str, float] = MappingProxyType(
    {"width": 10.0, "min_speed": 5.0, "reserve": 0.2, "operating_speed": 15.0}
)
DEFAULT_AIRCRAFT: Mapping[str, float] = MappingProxyType(
    {
        "radius": 2.08,
        "v_max": 20.0,
        "a_max": _A_MAX,
        "b_max": _A_MAX,
        "j_max": 20.0,
        "t_react": 1.0,
    }
)


class LoomConfigurationError(ValueError):
    """An entry of the section `loom` is unknown or invalid."""


def _number(section: Mapping[str, Any], key: str, default: float, path: str) -> float:
    value = section.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise LoomConfigurationError(f"{path}.{key}: must be a number, got {value!r}")
    return float(value)


def _numbers(
    raw: Any, defaults: Mapping[str, float], path: str
) -> Mapping[str, float]:
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise LoomConfigurationError(f"{path}: must be a mapping")
    for key in raw:
        if key not in defaults:
            raise LoomConfigurationError(f"{path}.{key}: unknown key")
    return MappingProxyType(
        {key: _number(raw, key, default, path) for key, default in defaults.items()}
    )


@dataclass(frozen=True)
class LoomParameters:
    url: str = ""
    rate: float = 5.0
    fleet: int = 1
    both_ends: bool = True
    demand_interval: float = 600.0
    lane: Mapping[str, float] = field(default_factory=lambda: DEFAULT_LANE)
    aircraft: Mapping[str, float] = field(default_factory=lambda: DEFAULT_AIRCRAFT)

    @property
    def enabled(self) -> bool:
        return bool(self.url)

    @classmethod
    def from_configuration(cls, configuration: Configuration) -> LoomParameters:
        raw = configuration.fields.get("loom") or {}
        if not isinstance(raw, Mapping):
            raise LoomConfigurationError("loom: must be a mapping")
        known = (
            "url",
            "rate",
            "fleet",
            "both_ends",
            "demand_interval",
            "lane",
            "aircraft",
        )
        for key in raw:
            if key not in known:
                raise LoomConfigurationError(f"loom.{key}: unknown key")
        url = os.environ.get(URL_VARIABLE, raw.get("url") or "")
        if not isinstance(url, str):
            raise LoomConfigurationError("loom.url: must be a string")
        fleet = raw.get("fleet", 1)
        if isinstance(fleet, bool) or not isinstance(fleet, int) or fleet < 0:
            raise LoomConfigurationError(
                f"loom.fleet: must be an integer >= 0, got {fleet!r}"
            )
        both_ends = raw.get("both_ends", True)
        if not isinstance(both_ends, bool):
            raise LoomConfigurationError(
                f"loom.both_ends: must be true or false, got {both_ends!r}"
            )
        rate = _number(raw, "rate", 5.0, "loom")
        if not rate > 0.0:
            raise LoomConfigurationError(f"loom.rate: must be > 0, got {rate!r}")
        interval = _number(raw, "demand_interval", 600.0, "loom")
        if interval < 0.0:
            raise LoomConfigurationError(
                f"loom.demand_interval: must be >= 0, got {interval!r}"
            )
        return cls(
            url=url.rstrip("/"),
            rate=rate,
            fleet=fleet,
            both_ends=both_ends,
            demand_interval=interval,
            lane=_numbers(raw.get("lane"), DEFAULT_LANE, "loom.lane"),
            aircraft=_numbers(raw.get("aircraft"), DEFAULT_AIRCRAFT, "loom.aircraft"),
        )
