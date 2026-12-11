from __future__ import annotations

import re

from engine.models import (
    CrossSpec,
    Diagnostic,
    EngineError,
    PlotSpec,
    SmaSpec,
    StrategySpec,
)

_IDENTIFIER = r"[A-Za-z_][A-Za-z0-9_]*"
_VERSION = re.compile(r"^//@version=(5|6)$")
_STRATEGY = re.compile(r'^strategy\(\s*"([^"\n]{1,80})"\s*\)$')
_CONSTANT = re.compile(rf"^({_IDENTIFIER})\s*=\s*(\d+)$")
_SMA = re.compile(rf"^({_IDENTIFIER})\s*=\s*ta\.sma\(close,\s*({_IDENTIFIER}|\d+)\s*\)$")
_CROSS = re.compile(
    rf"^({_IDENTIFIER})\s*=\s*ta\.(crossover|crossunder)\(\s*({_IDENTIFIER})\s*,\s*({_IDENTIFIER})\s*\)$"
)
_PLOT = re.compile(
    rf'^plot\(\s*({_IDENTIFIER})\s*,\s*title\s*=\s*"([^"\n]{{1,60}})"\s*\)$'
)


def _strip_comment(line: str) -> str:
    quoted = False
    escaped = False
    for index, character in enumerate(line):
        if escaped:
            escaped = False
            continue
        if character == "\\" and quoted:
            escaped = True
            continue
        if character == '"':
            quoted = not quoted
            continue
        if character == "/" and not quoted and line[index : index + 2] == "//":
            return line[:index].strip()
    return line.strip()


def parse_strategy(source: str) -> StrategySpec:
    try:
        source_size = len(source.encode("utf-8"))
    except UnicodeEncodeError as error:
        raise EngineError(
            Diagnostic("SOURCE_ENCODING", "Strategy source must contain valid Unicode text.")
        ) from error
    if source_size > 64 * 1024:
        raise EngineError(
            Diagnostic("SOURCE_TOO_LARGE", "Strategy source exceeds the 64 KiB limit.")
        )

    version: int | None = None
    strategy_name: str | None = None
    constants: dict[str, int] = {}
    pending_averages: list[tuple[str, str, int]] = []
    crosses: list[CrossSpec] = []
    plots: list[PlotSpec] = []
    declared_names: dict[str, int] = {}

    for line_number, raw_line in enumerate(source.splitlines(), start=1):
        version_match = _VERSION.fullmatch(raw_line.strip())
        if version_match:
            parsed_version = int(version_match.group(1))
            if version is not None and version != parsed_version:
                raise EngineError(
                    Diagnostic(
                        "MULTIPLE_PINE_VERSIONS",
                        "A script must declare only one Pine version.",
                        line_number,
                    )
                )
            version = parsed_version
            continue

        line = _strip_comment(raw_line)
        if not line:
            continue

        strategy_match = _STRATEGY.fullmatch(line)
        if strategy_match:
            if strategy_name is not None:
                raise EngineError(
                    Diagnostic("DUPLICATE_STRATEGY", "Only one strategy declaration is supported.", line_number)
                )
            strategy_name = strategy_match.group(1)
            continue

        constant_match = _CONSTANT.fullmatch(line)
        if constant_match:
            name, raw_value = constant_match.groups()
            _declare_name(declared_names, name, line_number)
            value = int(raw_value)
            if not 2 <= value <= 500:
                raise EngineError(
                    Diagnostic(
                        "SMA_LENGTH_OUT_OF_RANGE",
                        "SMA lengths must be between 2 and 500 bars.",
                        line_number,
                    )
                )
            constants[name] = value
            continue

        sma_match = _SMA.fullmatch(line)
        if sma_match:
            name, length_token = sma_match.groups()
            _declare_name(declared_names, name, line_number)
            pending_averages.append((name, length_token, line_number))
            continue

        cross_match = _CROSS.fullmatch(line)
        if cross_match:
            name, operation, left, right = cross_match.groups()
            _declare_name(declared_names, name, line_number)
            crosses.append(CrossSpec(name, operation, left, right, line_number))
            continue

        plot_match = _PLOT.fullmatch(line)
        if plot_match:
            series_name, title = plot_match.groups()
            plots.append(PlotSpec(series_name, title, line_number))
            continue

        raise EngineError(
            Diagnostic(
                "UNSUPPORTED_STATEMENT",
                (
                    "This starter engine supports strategy declarations, integer constants, "
                    "ta.sma(close, length), ta.crossover/crossunder, and plot()."
                ),
                line_number,
            )
        )

    if version not in (5, 6):
        raise EngineError(
            Diagnostic("PINE_VERSION_REQUIRED", "Add //@version=5 or //@version=6.")
        )
    if strategy_name is None:
        raise EngineError(
            Diagnostic("STRATEGY_REQUIRED", 'Add a strategy declaration, for example strategy("SMA Cross").')
        )

    averages: list[SmaSpec] = []
    for name, length_token, line_number in pending_averages:
        try:
            length = int(length_token) if length_token.isdigit() else constants[length_token]
        except KeyError as error:
            raise EngineError(
                Diagnostic("UNKNOWN_LENGTH", f"Unknown SMA length constant: {length_token}.", line_number)
            ) from error
        if not 2 <= length <= 500:
            raise EngineError(
                Diagnostic(
                    "SMA_LENGTH_OUT_OF_RANGE",
                    "SMA lengths must be between 2 and 500 bars.",
                    line_number,
                )
            )
        averages.append(SmaSpec(name, length))

    average_names = {average.name for average in averages}
    for cross in crosses:
        if cross.left not in average_names or cross.right not in average_names:
            raise EngineError(
                Diagnostic(
                    "CROSS_REQUIRES_SMA",
                    "Crossover inputs must reference declared SMA series.",
                    cross.line,
                )
            )
    for plot in plots:
        if plot.series not in average_names:
            raise EngineError(
                Diagnostic(
                    "PLOT_REQUIRES_SMA",
                    f"Plot references unknown SMA series: {plot.series}.",
                    plot.line,
                )
            )

    entries = [cross for cross in crosses if cross.operation == "crossover"]
    exits = [cross for cross in crosses if cross.operation == "crossunder"]
    if len(entries) != 1 or len(exits) != 1:
        raise EngineError(
            Diagnostic(
                "ENTRY_EXIT_REQUIRED",
                (
                    "Define exactly one ta.crossover entry and one ta.crossunder exit "
                    "for the long-only starter backtest."
                ),
            )
        )
    if not averages:
        raise EngineError(Diagnostic("SMA_REQUIRED", "Define at least one ta.sma(close, length) series."))
    if not plots:
        raise EngineError(Diagnostic("PLOT_REQUIRED", "Plot at least one declared SMA series."))

    return StrategySpec(strategy_name, version, tuple(averages), tuple(crosses), tuple(plots))


def _declare_name(names: dict[str, int], name: str, line_number: int) -> None:
    if name in names:
        raise EngineError(
            Diagnostic(
                "DUPLICATE_NAME",
                f"Name {name!r} is already declared on line {names[name]}.",
                line_number,
            )
        )
    names[name] = line_number
