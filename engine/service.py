from __future__ import annotations

from typing import Any

from engine.backtest import run_backtest
from engine.codegen import generate_javascript, generate_python
from engine.models import Diagnostic, EngineError
from engine.parser import parse_strategy
from engine.runtime import evaluate_series


def execute_strategy(
    source: str,
    bars: list[dict[str, Any]],
    config: dict[str, Any],
    instrument: dict[str, Any],
) -> dict[str, Any]:
    spec = parse_strategy(source)
    runtime = evaluate_series(spec, bars)
    effective_config = dict(config)
    effective_config.setdefault("point_value", instrument["point_value"])
    backtest = run_backtest(spec, bars, runtime, effective_config)

    return {
        "strategy": {
            "name": spec.name,
            "pine_version": spec.pine_version,
            "engine": "zTranspiler Python reference engine 0.1.0",
            "supported_features": ["ta.sma", "ta.crossover", "ta.crossunder", "plot"],
        },
        "instrument": instrument,
        "bars": bars,
        "series": runtime["series"],
        "signals": runtime["signals"],
        "backtest": backtest,
        "generated": {
            "python": generate_python(spec),
            "javascript": generate_javascript(spec),
        },
    }


def diagnostic_payload(error: EngineError) -> dict[str, Any]:
    return {"error": error.diagnostic.as_dict()}


def internal_error_payload() -> dict[str, Any]:
    return {
        "error": Diagnostic(
            "ENGINE_INTERNAL_ERROR",
            "The engine could not complete this request. Check server logs using the request ID.",
            phase="infrastructure",
        ).as_dict()
    }
