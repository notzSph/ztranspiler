from __future__ import annotations

from math import isfinite
from typing import Any

from engine.models import Diagnostic, EngineError, StrategySpec


def run_backtest(
    spec: StrategySpec,
    bars: list[dict[str, Any]],
    runtime: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    _validate_bars(bars)
    quantity = _bounded_number(config, "quantity", 1.0, 0.000001, 1_000_000_000.0)
    point_value = _bounded_number(config, "point_value", 1.0, 0.000001, 1_000_000.0)
    commission = _bounded_number(config, "commission_per_unit", 0.0, 0.0, 100_000.0)
    slippage_bps = _bounded_number(config, "slippage_bps", 0.0, 0.0, 500.0)
    starting_cash = _bounded_number(config, "starting_cash", 10_000.0, 1.0, 1_000_000_000_000.0)

    entry_events = runtime["signals"][runtime["entry_signal"]]
    exit_events = runtime["signals"][runtime["exit_signal"]]
    cash = starting_cash
    position: dict[str, Any] | None = None
    pending: str | None = None
    trades: list[dict[str, Any]] = []
    equity_curve: list[dict[str, Any]] = []
    entry_fee = quantity * commission
    slippage_rate = slippage_bps / 10_000.0

    for index, bar in enumerate(bars):
        if pending == "entry" and position is None:
            fill_price = float(bar["open"]) * (1.0 + slippage_rate)
            cash -= entry_fee
            position = {
                "entry_index": index,
                "entry_timestamp": bar["timestamp"],
                "entry_price": fill_price,
                "entry_fee": entry_fee,
            }
        elif pending == "exit" and position is not None:
            fill_price = float(bar["open"]) * (1.0 - slippage_rate)
            gross_pnl = (fill_price - position["entry_price"]) * quantity * point_value
            exit_fee = quantity * commission
            cash += gross_pnl - exit_fee
            net_pnl = gross_pnl - position["entry_fee"] - exit_fee
            trades.append(
                {
                    "entry_timestamp": position["entry_timestamp"],
                    "exit_timestamp": bar["timestamp"],
                    "entry_price": position["entry_price"],
                    "exit_price": fill_price,
                    "quantity": quantity,
                    "gross_pnl": gross_pnl,
                    "fees": position["entry_fee"] + exit_fee,
                    "net_pnl": net_pnl,
                    "return_pct": net_pnl / starting_cash * 100.0,
                    "bars_held": index - position["entry_index"],
                }
            )
            position = None

        pending = None
        mark_price = float(bar["close"])
        unrealized = 0.0
        if position is not None:
            unrealized = (mark_price - position["entry_price"]) * quantity * point_value
        equity_curve.append(
            {
                "timestamp": bar["timestamp"],
                "equity": cash + unrealized,
            }
        )

        if position is None and entry_events[index]:
            pending = "entry"
        elif position is not None and exit_events[index]:
            pending = "exit"

    open_position = None
    if position is not None:
        last_price = float(bars[-1]["close"])
        open_position = {
            "entry_timestamp": position["entry_timestamp"],
            "entry_price": position["entry_price"],
            "quantity": quantity,
            "unrealized_pnl": (last_price - position["entry_price"]) * quantity * point_value,
        }

    summary = _summarize(equity_curve, trades, open_position, starting_cash)
    return {
        "summary": summary,
        "trades": trades,
        "equity_curve": equity_curve,
        "open_position": open_position,
        "pending_order_at_dataset_end": pending,
        "assumptions": {
            "fill_policy": "Signals are evaluated on a closed bar and filled at the next bar open.",
            "position_mode": "Long only, one position at a time.",
            "quantity": quantity,
            "point_value": point_value,
            "commission_per_unit_per_side": commission,
            "slippage_bps_per_side": slippage_bps,
            "starting_cash": starting_cash,
            "open_positions_are_not_force_closed": True,
        },
    }


def _validate_bars(bars: list[dict[str, Any]]) -> None:
    if not bars:
        raise EngineError(Diagnostic("NO_BARS", "The selected sample dataset has no bars.", phase="runtime"))
    if len(bars) > 100_000:
        raise EngineError(
            Diagnostic("BAR_LIMIT", "The starter engine accepts at most 100,000 bars per run.", phase="runtime")
        )
    previous_timestamp = ""
    required_fields = ("timestamp", "open", "high", "low", "close", "volume")
    for index, bar in enumerate(bars):
        if any(field not in bar for field in required_fields):
            raise EngineError(
                Diagnostic("INVALID_BAR", f"Bar {index} is missing a required field.", phase="runtime")
            )
        timestamp = str(bar["timestamp"])
        if timestamp <= previous_timestamp:
            raise EngineError(
                Diagnostic("BAR_ORDER", f"Timestamp order is invalid at bar {index}.", phase="runtime")
            )
        previous_timestamp = timestamp
        try:
            values = [float(bar[field]) for field in ("open", "high", "low", "close", "volume")]
        except (TypeError, ValueError) as error:
            raise EngineError(
                Diagnostic("INVALID_BAR", f"Bar {index} contains a non-numeric value.", phase="runtime")
            ) from error
        if not all(isfinite(value) for value in values):
            raise EngineError(
                Diagnostic("NON_FINITE_BAR", f"Bar {index} contains a non-finite value.", phase="runtime")
            )
        open_price, high, low, close, volume = values
        if low > min(open_price, close) or high < max(open_price, close) or low > high or volume < 0:
            raise EngineError(
                Diagnostic("INVALID_OHLC", f"OHLC/volume values are invalid at bar {index}.", phase="runtime")
            )


def _bounded_number(
    config: dict[str, Any],
    key: str,
    default: float,
    minimum: float,
    maximum: float,
) -> float:
    try:
        value = float(config.get(key, default))
    except (TypeError, ValueError) as error:
        raise EngineError(
            Diagnostic("INVALID_CONFIG", f"{key} must be a number.", phase="backtest")
        ) from error
    if not isfinite(value) or not minimum <= value <= maximum:
        raise EngineError(
            Diagnostic(
                "CONFIG_OUT_OF_RANGE",
                f"{key} must be between {minimum:g} and {maximum:g}.",
                phase="backtest",
            )
        )
    return value


def _summarize(
    equity_curve: list[dict[str, Any]],
    trades: list[dict[str, Any]],
    open_position: dict[str, Any] | None,
    starting_cash: float,
) -> dict[str, Any]:
    final_equity = equity_curve[-1]["equity"] if equity_curve else starting_cash
    peak = starting_cash
    max_drawdown = 0.0
    for point in equity_curve:
        equity = point["equity"]
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak * 100.0)

    winners = [trade["net_pnl"] for trade in trades if trade["net_pnl"] > 0]
    losers = [trade["net_pnl"] for trade in trades if trade["net_pnl"] < 0]
    gross_losses = abs(sum(losers))
    profit_factor = sum(winners) / gross_losses if gross_losses else None
    return {
        "bars": len(equity_curve),
        "closed_trades": len(trades),
        "winning_trades": len(winners),
        "win_rate_pct": len(winners) / len(trades) * 100.0 if trades else None,
        "profit_factor": profit_factor,
        "net_profit": final_equity - starting_cash,
        "total_return_pct": (final_equity - starting_cash) / starting_cash * 100.0,
        "max_drawdown_pct": max_drawdown,
        "final_equity": final_equity,
        "has_open_position": open_position is not None,
    }
