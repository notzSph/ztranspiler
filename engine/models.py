from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Diagnostic:
    code: str
    message: str
    line: int | None = None
    severity: str = "error"
    phase: str = "parse"

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "line": self.line,
            "severity": self.severity,
            "phase": self.phase,
        }


class EngineError(Exception):
    def __init__(self, diagnostic: Diagnostic) -> None:
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic


@dataclass(frozen=True)
class SmaSpec:
    name: str
    length: int


@dataclass(frozen=True)
class CrossSpec:
    name: str
    operation: str
    left: str
    right: str
    line: int


@dataclass(frozen=True)
class PlotSpec:
    series: str
    title: str
    line: int


@dataclass(frozen=True)
class StrategySpec:
    name: str
    pine_version: int
    averages: tuple[SmaSpec, ...]
    crosses: tuple[CrossSpec, ...]
    plots: tuple[PlotSpec, ...]
