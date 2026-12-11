from __future__ import annotations

import json

from engine.models import StrategySpec


def generate_python(spec: StrategySpec) -> str:
    lines = [
        "from __future__ import annotations",
        "",
        "def run(close: list[float]) -> dict[str, list[float | bool | None]]:",
        "    size = len(close)",
    ]
    local_names: dict[str, str] = {}

    for index, average in enumerate(spec.averages):
        local_name = f"series_{index}"
        local_names[average.name] = local_name
        lines.extend(
            [
                f"    {local_name}: list[float | None] = [None] * size",
                "    rolling_sum = 0.0",
                "    for bar_index, value in enumerate(close):",
                "        rolling_sum += value",
                f"        if bar_index >= {average.length}:",
                f"            rolling_sum -= close[bar_index - {average.length}]",
                f"        if bar_index + 1 >= {average.length}:",
                f"            {local_name}[bar_index] = rolling_sum / {average.length}",
            ]
        )

    for index, cross in enumerate(spec.crosses):
        signal_name = f"signal_{index}"
        left = local_names[cross.left]
        right = local_names[cross.right]
        if cross.operation == "crossover":
            current_operator = ">"
            previous_operator = "<="
        else:
            current_operator = "<"
            previous_operator = ">="

        lines.extend(
            [
                f"    {signal_name} = [False] * size",
                "    for bar_index in range(1, size):",
                "        values = (",
                f"            {left}[bar_index - 1],",
                f"            {right}[bar_index - 1],",
                f"            {left}[bar_index],",
                f"            {right}[bar_index],",
                "        )",
                "        if all(value is not None for value in values):",
                f"            current_left = {left}[bar_index]",
                f"            current_right = {right}[bar_index]",
                f"            previous_left = {left}[bar_index - 1]",
                f"            previous_right = {right}[bar_index - 1]",
                f"            crossed_now = current_left {current_operator} current_right",
                f"            was_other_side = previous_left {previous_operator} previous_right",
                f"            {signal_name}[bar_index] = crossed_now and was_other_side",
            ]
        )
        local_names[cross.name] = signal_name

    result_items = [
        f"        {json.dumps(average.name)}: {local_names[average.name]},"
        for average in spec.averages
    ]
    result_items.extend(
        f"        {json.dumps(cross.name)}: {local_names[cross.name]},"
        for cross in spec.crosses
    )
    lines.extend(["    return {", *result_items, "    }", ""])
    return "\n".join(lines)


def generate_javascript(spec: StrategySpec) -> str:
    lines = [
        "export function run(close) {",
        "  const size = close.length;",
    ]
    local_names: dict[str, str] = {}

    for index, average in enumerate(spec.averages):
        local_name = f"series{index}"
        local_names[average.name] = local_name
        lines.extend(
            [
                f"  const {local_name} = Array(size).fill(null);",
                "  let rollingSum = 0;",
                "  for (let barIndex = 0; barIndex < size; barIndex += 1) {",
                "    rollingSum += close[barIndex];",
                f"    if (barIndex >= {average.length}) {{",
                f"      rollingSum -= close[barIndex - {average.length}];",
                "    }",
                f"    if (barIndex + 1 >= {average.length}) {{",
                f"      {local_name}[barIndex] = rollingSum / {average.length};",
                "    }",
                "  }",
            ]
        )

    for index, cross in enumerate(spec.crosses):
        signal_name = f"signal{index}"
        left = local_names[cross.left]
        right = local_names[cross.right]
        if cross.operation == "crossover":
            current_operator = ">"
            previous_operator = "<="
        else:
            current_operator = "<"
            previous_operator = ">="

        lines.extend(
            [
                f"  const {signal_name} = Array(size).fill(false);",
                "  for (let barIndex = 1; barIndex < size; barIndex += 1) {",
                "    const values = [",
                f"      {left}[barIndex - 1],",
                f"      {right}[barIndex - 1],",
                f"      {left}[barIndex],",
                f"      {right}[barIndex],",
                "    ];",
                "    if (values.every((value) => value !== null)) {",
                f"      const crossedNow = {left}[barIndex] {current_operator} {right}[barIndex];",
                f"      const wasOtherSide = {left}[barIndex - 1] {previous_operator} {right}[barIndex - 1];",
                f"      {signal_name}[barIndex] = crossedNow && wasOtherSide;",
                "    }",
                "  }",
            ]
        )
        local_names[cross.name] = signal_name

    result_items = [
        f"    {json.dumps(average.name)}: {local_names[average.name]},"
        for average in spec.averages
    ]
    result_items.extend(
        f"    {json.dumps(cross.name)}: {local_names[cross.name]},"
        for cross in spec.crosses
    )
    lines.extend(["  return {", *result_items, "  };", "}", ""])
    return "\n".join(lines)
