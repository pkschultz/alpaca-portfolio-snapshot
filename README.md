# Alpaca Portfolio Snapshot

A small, read-only command-line tool that pulls an Alpaca **paper trading** account through the Trading API and prints one view of where it stands: equity and day P&L, gross and net exposure, position weights, concentration, recent orders, and a few plain-English risk flags.

I built it to get hands-on with Alpaca's API and the `alpaca-py` SDK, and to answer the first question I'd ask of any account each morning: *what do I own, how much of it, and is anything out of line?*

## What it shows

- **Account**: equity, day P&L vs. the prior close, cash, buying power, long and short market value
- **Exposure**: gross and net exposure as a % of equity
- **Positions**: sorted by size, with average entry, last price, weight, unrealized P&L and today's move
- **Concentration**: largest position, top 5, and the mix by asset class
- **Recent orders**: the last N closed orders with fill quantity, average fill price and final status
- **Flags**: any position over a weight limit (20% by default), margin use, negative cash, account blocks, and rejected or expired orders

## Safety

- **Read-only.** It never places, changes or cancels an order.
- **Paper only.** `paper=True` is hard-coded in `TradingClient`, so it can't connect to a live account.
- **No keys in the repo.** Keys come from environment variables (or a local `.env`, which is git-ignored).

## Setup

Requires Python 3.10+.

```bash
git clone https://github.com/<your-username>/alpaca-portfolio-snapshot.git
cd alpaca-portfolio-snapshot
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then paste in your paper API key and secret
```

Paper keys are free. Sign in at [app.alpaca.markets](https://app.alpaca.markets), switch to the paper account, and generate keys from the API Keys panel.

## Usage

```bash
python snapshot.py                  # text report, last 10 closed orders
python snapshot.py --orders 25      # show more order history (0 to skip)
python snapshot.py --max-weight 15  # tighter concentration limit
python snapshot.py --json           # JSON for piping into other tools
```

## Sample output

This uses the made-up account from the test suite, not a real one.

```
Alpaca paper account PA0000TEST  (ACTIVE)   as of 2026-12-09T00:00:00+00:00

  Equity               $100,000.00
  Day P&L                $1,000.00   +1.01%
  Cash                  $40,000.00
  Buying power         $150,000.00
  Long MV               $70,000.00
  Short MV             -$10,000.00
  Gross / net          80.0% / 60.0% of equity

Positions (4)
  Symbol    Side           Qty   Avg entry       Price      Mkt value  Weight      Unrl P&L    P&L %    Today
  -----------------------------------------------------------------------------------------------------------
  AAPL      long           100      200.00      250.00     $25,000.00   25.0%     $5,000.00  +25.00%   +1.00%
  MSFT      long            50      400.00      450.00     $22,500.00   22.5%     $2,500.00  +12.50%   +1.00%
  SPY       long            40      550.00      562.50     $22,500.00   22.5%       $500.00   +2.27%   +1.00%
  TSLA      short          -40      260.00      250.00    -$10,000.00   10.0%       $400.00   +3.85%   +1.00%

Concentration   top position 25.0%   top 5 80.0%
Asset classes   us_equity 80.0%

Recent closed orders (1)
  Submitted (UTC)     Symbol    Side  Type           Qty    Filled    Avg fill      Status
  2026-12-08 14:30:00 AAPL      buy   limit          100       100      200.00      filled

Flags
  ! AAPL is 25.0% of equity (limit 20%)
  ! MSFT is 22.5% of equity (limit 20%)
  ! SPY is 22.5% of equity (limit 20%)
```

## How it's built

One file, `snapshot.py`, in three parts:

1. **`fetch()`**: the only code that talks to Alpaca. It calls `get_account()`, `get_all_positions()` and `get_orders()` (closed orders).
2. **`build_snapshot()`**: pure functions that turn those objects into a `Snapshot` and compute weights, exposure, concentration and flags. No network calls, so it's easy to test.
3. **`render_text()`**: formats the report. `--json` dumps the same `Snapshot` instead.

A few things I noticed while building it:

- Alpaca returns most money fields as **strings** (to avoid float rounding), so everything is converted explicitly.
- `short_market_value` comes back **negative**, so exposure and weights use absolute values.
- `pattern_day_trader` and `daytrade_count` were **removed from account responses on July 6, 2026** with the FINRA intraday-margin migration, and `alpaca-py` now marks them deprecated. I left out a PDT check for that reason. `Order.order_type` is also deprecated in favor of `Order.type`.

## Tests

The tests build real `alpaca-py` model objects from sample API payloads, so they run offline with no keys.

```bash
pip install -r requirements-dev.txt
pytest -q
```

## Not included (yet)

- Live accounts (on purpose)
- Options and crypto specifics such as Greeks or 24/7 pricing (they show up as positions, but without asset-specific fields)
- Execution quality, for example comparing fill prices to the limit price or the market at the time of the order
- Equity curve from `get_portfolio_history()`
- Scheduling, for example a daily snapshot written to a file
