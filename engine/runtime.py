from __future__ import annotations

from typing import Any

from engine.models import StrategySpec


def simple_moving_average(values: list[float], length: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    rolling_sum = 0.0

    for index, value in enumerate(values):
        rolling_sum += value
        if index >= length:
            rolling_sum -= values[index - length]
        if index + 1 >= length:
            result[index] = rolling_sum / length

    return result


def crosses_over(left: list[float | None], right: list[float | None]) -> list[bool]:
    events = [False] * len(left)
    for index in range(1, len(left)):
        previous_left = left[index - 1]
        previous_right = right[index - 1]
        current_left = left[index]
        current_right = right[index]
        if None not in (previous_left, previous_right, current_left, current_right):
            events[index] = current_left > current_right and previous_left <= previous_right
    return events


def crosses_under(left: list[float | None], right: list[float | None]) -> list[bool]:
    events = [False] * len(left)
    for index in range(1, len(left)):
        previous_left = left[index - 1]
        previous_right = right[index - 1]
        current_left = left[index]
        current_right = right[index]
        if None not in (previous_left, previous_right, current_left, current_right):
            events[index] = current_left < current_right and previous_left >= previous_right
    return events


def evaluate_series(spec: StrategySpec, bars: list[dict[str, Any]]) -> dict[str, Any]:
    closes = [float(bar["close"]) for bar in bars]
    series = {
        average.name: simple_moving_average(closes, average.length)
        for average in spec.averages
    }
    cross_results = {}
    for cross in spec.crosses:
        left = series[cross.left]
        right = series[cross.right]
        if cross.operation == "crossover":
            cross_results[cross.name] = crosses_over(left, right)
        else:
            cross_results[cross.name] = crosses_under(left, right)

    return {
        "series": series,
        "signals": cross_results,
        "entry_signal": next(
            cross.name for cross in spec.crosses if cross.operation == "crossover"
        ),
        "exit_signal": next(
            cross.name for cross in spec.crosses if cross.operation == "crossunder"
        ),
    }
