"""A report on what the game shows, to check our assumptions about it.

Only reads. Every section is collected on its own, so that one failure does not
hide the others.
"""

import json
import platform
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from .game.client import PitMenu as RawPitMenu
from .game.pit_menu import PitMenu
from .game.telemetry import Telemetry
from .version import VERSION


class _Client(Protocol):
    def get_pit_menu(self) -> RawPitMenu: ...


class _Reader(Protocol):
    def read(self) -> Telemetry | None: ...


def collect(client: _Client, reader: _Reader) -> dict[str, Any]:
    raw = _attempt(client.get_pit_menu)
    menu = PitMenu(raw) if isinstance(raw, list) else None
    return {
        "system": {
            "version": VERSION,
            "python": platform.python_version(),
            "os": platform.platform(),
        },
        "telemetry": _attempt(lambda: _telemetry(reader.read())),
        # How the assistant understands the menu, to compare with the raw one.
        "understood": None if menu is None else _understood(menu),
        "pit_menu": raw,
    }


def save(report: dict[str, Any], folder: Path, now: datetime) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"diagnostics-{now:%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), "utf-8")
    return path


def _understood(menu: PitMenu) -> dict[str, Any]:
    parts: dict[str, Callable[[], Any]] = {
        "tyres": lambda: _tyres(menu.tyres),
        "tyre_options": lambda: {
            wheel.value: [c.value if c else None for c in compounds]
            for wheel, compounds in menu.tyre_options.items()
        },
    }
    parts |= {
        "repair": lambda: menu.repair.value,
        "repair_options": lambda: [
            option.value if option else None for option in menu.repair_options
        ],
    }
    if menu.uses_energy:
        parts |= {
            "energy": lambda: menu.energy,
            "fuel_ratio": lambda: menu.fuel_ratio,
            "fuel_ratios": lambda: menu.fuel_ratios,
        }
    else:
        parts |= {"fuel": lambda: menu.fuel, "fuel_options": lambda: menu.fuel_options}
    return {name: _attempt(read) for name, read in parts.items()}


def _telemetry(now: Telemetry | None) -> dict[str, Any] | None:
    return None if now is None else asdict(now) | {"tyres": _tyres(now.tyres)}


def _tyres(tyres: dict) -> dict[str, str | None]:
    return {w.value: c.value if c else None for w, c in tyres.items()}


def _attempt(read: Callable[[], Any]) -> Any:
    try:
        return read()
    except Exception as error:
        return {"error": f"{type(error).__name__}: {error}"}
