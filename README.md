# zTranspiler

**Product:** zTranspiler, Strategy Portability and Research Studio
**Project directory:** /work/projects/ztranspiler

A working local-first starter with its own strategy parser, indicator evaluator, backtester, Python/JavaScript code generator, and browser dashboard. The implementation uses Python's standard library and has no package install step. It runs only on bundled deterministic synthetic CSV data.

## Run the dashboard

From this directory:

    python3 -m app.server

Open http://127.0.0.1:8765. The server binds to loopback only. The dashboard starts with the SMA block builder, loads the EUR/USD sample, runs the engine, draws OHLC and SMA series, and shows the trade ledger and metrics. Switch to Pine Source to edit the supported script. Ctrl+Enter runs it.

Run the engine without the webapp:

    python3 -m engine --source examples/dual_sma_cross.pine --symbol EURUSD

Choose any bundled symbol: EURUSD, ES, XAUUSD, CL, MSFT, US10Y, or SPY.

## Working vertical slice

- The parser accepts Pine v5/v6 version tags, one strategy declaration, integer constants, ta.sma(close, length), one crossover entry, one crossunder exit, and plot(). Other statements fail with a stable diagnostic and line number. SMA lengths are bounded to 2 through 500.
- The reference evaluator computes rolling SMA series and exact crossover/crossunder events. Warm-up values are null, never zero.
- The long-only backtester evaluates closed bars and fills signals at the next bar open. It tracks one position, quantity, point value, optional commission and slippage, realized/unrealized P&L, drawdown, win rate, and profit factor. It does not force-close an open position at the last bar and does not model margin or buying power.
- The code generator emits standalone Python and JavaScript functions for the accepted SMA/cross subset. The dashboard displays generated code as text. It never executes generated source.
- The no-code block builder sets fast/slow lengths and composes the accepted strategy source. Invalid lengths are blocked before submission.
- Seven synthetic datasets cover FX, financial futures, spot commodities, commodity futures, equity, bonds, and ETF. Each CSV and manifest is local and clearly identified as synthetic, not market data. Regenerate the fixtures with `python3 scripts/generate_sample_data.py`.

## Run assumptions

The UI displays quantity, commission per unit per side, and slippage basis points. Defaults are zero commission and zero slippage, so results are gross of costs unless changed. Point value is loaded from the sample manifest. Results are in the instrument's listed currency. Signals generated on the final bar remain unfilled because no next bar exists.

## Limits and safety

This is a local starter, not a production trading system. It has no user accounts, live data, broker APIs, order routing, portfolio allocation, intrabar fills, multi-timeframe Pine, or full Pine compatibility. Strategy source is capped at 64 KiB, a run is capped at 100,000 bars, and request bodies at 128 KiB. The server accepts same-origin local requests only and serves a strict static-file allowlist.

The current vertical slice is the Python reference engine. The roadmap's Rust engine is a later port of these explicit semantics; keep parity fixtures when replacing it. The dashboard is dependency-free HTML/CSS/JavaScript now, with the React/TypeScript product shell specified in the roadmap.

## Repository map

- engine/: parser, models, runtime, backtest, code generation, CLI
- app/server.py: loopback HTTP server and API
- web/: dashboard, chart canvas, block builder
- data/samples/: synthetic OHLCV and instrument manifest
- examples/: supported Pine-subset strategy
- docs/: technical architecture and 10 x 20-hour roadmap; supplied ZIP preserved in docs/reference
