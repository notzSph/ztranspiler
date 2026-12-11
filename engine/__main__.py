from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

from engine.models import EngineError
from engine.service import execute_strategy

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "samples"


def _load_inputs(symbol: str, source_path: Path) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    manifest = json.loads((SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    instrument = next(
        (item for item in manifest["instruments"] if item["symbol"] == symbol),
        None,
    )
    if instrument is None:
        raise ValueError(f"Unknown sample instrument: {symbol}")
    bars = []
    with (SAMPLES / instrument["file"]).open("r", newline="", encoding="utf-8") as csv_file:
        for row in csv.DictReader(csv_file):
            bars.append(
                {
                    "timestamp": row["timestamp"],
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                }
            )
    public_instrument = {key: value for key, value in instrument.items() if key != "file"}
    return source_path.read_text(encoding="utf-8"), bars, public_instrument


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the zTranspiler strategy engine on bundled sample data.")
    parser.add_argument("--source", type=Path, default=ROOT / "examples" / "dual_sma_cross.pine")
    parser.add_argument("--symbol", default="EURUSD")
    parser.add_argument("--quantity", type=float)
    parser.add_argument("--commission-per-unit", type=float, default=0.0)
    parser.add_argument("--slippage-bps", type=float, default=0.0)
    arguments = parser.parse_args()

    try:
        source, bars, instrument = _load_inputs(arguments.symbol, arguments.source)
        config = {
            "quantity": (
                arguments.quantity
                if arguments.quantity is not None
                else instrument["default_quantity"]
            ),
            "point_value": instrument["point_value"],
            "commission_per_unit": arguments.commission_per_unit,
            "slippage_bps": arguments.slippage_bps,
            "starting_cash": 10_000,
        }
        result = execute_strategy(source, bars, config, instrument)
    except EngineError as error:
        print(json.dumps({"error": error.diagnostic.as_dict()}, indent=2), file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(json.dumps({"error": {"code": "INPUT_ERROR", "message": str(error)}}), file=sys.stderr)
        return 2

    json.dump(result, sys.stdout, indent=2, allow_nan=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
