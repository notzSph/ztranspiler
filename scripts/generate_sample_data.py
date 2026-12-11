from __future__ import annotations

import csv
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_ROOT = PROJECT_ROOT / "data" / "samples"
PROFILES = {
    "EURUSD": (1.0800, 0.000018, 0.0019, 0.00017, 1000),
    "ES": (5200.0, 0.24, 21.0, 4.2, 900),
    "XAUUSD": (2050.0, 0.18, 8.0, 2.1, 150),
    "CL": (72.0, 0.004, 1.25, 0.24, 1200),
    "MSFT": (420.0, 0.035, 8.5, 1.1, 500),
    "US10Y": (100.0, 0.001, 0.17, 0.035, 20),
    "SPY": (480.0, 0.025, 7.5, 0.75, 1200),
}
FIELDNAMES = ["timestamp", "open", "high", "low", "close", "volume"]


def main() -> None:
    manifest_path = SAMPLE_ROOT / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    start = datetime(2025, 1, 6, 9, tzinfo=timezone.utc)

    for instrument in manifest["instruments"]:
        symbol = instrument["symbol"]
        base, drift, amplitude, spread, base_volume = PROFILES[symbol]
        timestamp = start
        prior_close = base
        rows = []

        for index in range(420):
            while timestamp.weekday() >= 5:
                timestamp += timedelta(hours=1)

            wave = math.sin(index / 15.0) + 0.38 * math.sin(index / 5.2)
            close = base + drift * index + amplitude * wave
            open_price = prior_close
            high = max(open_price, close) + spread * (0.65 + 0.12 * math.sin(index / 3.0))
            low = min(open_price, close) - spread * (0.65 + 0.12 * math.cos(index / 4.0))
            volume = base_volume + (index * 37) % (base_volume + 1)
            rows.append(
                {
                    "timestamp": timestamp.isoformat().replace("+00:00", "Z"),
                    "open": f"{open_price:.8f}",
                    "high": f"{high:.8f}",
                    "low": f"{low:.8f}",
                    "close": f"{close:.8f}",
                    "volume": str(volume),
                }
            )
            prior_close = close
            timestamp += timedelta(hours=1)

        output_path = SAMPLE_ROOT / instrument["file"]
        with output_path.open("w", newline="", encoding="utf-8") as output_file:
            writer = csv.DictWriter(output_file, fieldnames=FIELDNAMES)
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
