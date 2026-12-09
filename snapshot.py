"""Portfolio snapshot for an Alpaca paper trading account.

Pulls the account, open positions and recent orders through Alpaca's Trading
API and prints one view of where the account stands: equity and day P&L,
exposure, position weights, concentration, and a few simple risk flags.

It is read-only. It never places, changes or cancels an order, and it only
connects to the paper environment.

Usage:
    python snapshot.py                 # text report
    python snapshot.py --orders 20     # include the last 20 closed orders
    python snapshot.py --json          # machine-readable output
    python snapshot.py --max-weight 15 # flag any position over 15% of equity
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

# --------------------------------------------------------------------------
# Data model. Kept separate from the API so the math can be tested offline.
# --------------------------------------------------------------------------


def num(value: Any) -> float:
    """Alpaca returns most money fields as strings. Convert, treating None as 0."""
    if value is None or value == "":
        return 0.0
    return float(value)


def enum_text(value: Any) -> str:
    """alpaca-py uses enums for side, status, etc. Return the plain value."""
    return str(getattr(value, "value", value) or "")


@dataclass
class PositionRow:
    symbol: str
    asset_class: str
    side: str
    qty: float
    avg_entry: float
    price: float
    market_value: float
    unrealized_pl: float
    unrealized_pl_pct: float
    change_today_pct: float
    weight_pct: float = 0.0  # share of equity, filled in by build_snapshot


@dataclass
class OrderRow:
    submitted_at: str
    symbol: str
    side: str
    order_type: str
    qty: float
    filled_qty: float
    filled_avg_price: float
    limit_price: float | None
    status: str


@dataclass
class Snapshot:
    as_of: str
    account_number: str
    status: str
    equity: float
    last_equity: float
    day_pl: float
    day_pl_pct: float
    cash: float
    buying_power: float
    long_market_value: float
    short_market_value: float
    gross_exposure_pct: float
    net_exposure_pct: float
    maintenance_margin: float
    positions: list[PositionRow] = field(default_factory=list)
    by_asset_class: dict[str, float] = field(default_factory=dict)
    top_position_pct: float = 0.0
    top5_pct: float = 0.0
    orders: list[OrderRow] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)


def to_position_row(p: Any) -> PositionRow:
    return PositionRow(
        symbol=p.symbol,
        asset_class=enum_text(p.asset_class),
        side=enum_text(p.side),
        qty=num(p.qty),
        avg_entry=num(p.avg_entry_price),
        price=num(p.current_price),
        market_value=num(p.market_value),
        unrealized_pl=num(p.unrealized_pl),
        unrealized_pl_pct=num(p.unrealized_plpc) * 100,
        change_today_pct=num(p.change_today) * 100,
    )


def to_order_row(o: Any) -> OrderRow:
    submitted = o.submitted_at
    return OrderRow(
        submitted_at=submitted.isoformat() if isinstance(submitted, datetime) else str(submitted or ""),
        symbol=o.symbol or "",
        side=enum_text(o.side),
        order_type=enum_text(o.type),
        qty=num(o.qty),
        filled_qty=num(o.filled_qty),
        filled_avg_price=num(o.filled_avg_price),
        limit_price=num(o.limit_price) if o.limit_price is not None else None,
        status=enum_text(o.status),
    )


def build_snapshot(
    account: Any,
    positions: Iterable[Any],
    orders: Iterable[Any] = (),
    max_weight_pct: float = 20.0,
    as_of: datetime | None = None,
) -> Snapshot:
    """Turn raw account/position/order objects into a Snapshot with derived numbers."""
    equity = num(account.equity)
    last_equity = num(account.last_equity)
    long_mv = num(account.long_market_value)
    short_mv = num(account.short_market_value)  # Alpaca reports this as a negative number

    rows = sorted((to_position_row(p) for p in positions), key=lambda r: abs(r.market_value), reverse=True)
    for r in rows:
        r.weight_pct = abs(r.market_value) / equity * 100 if equity else 0.0

    by_class: dict[str, float] = {}
    for r in rows:
        by_class[r.asset_class] = by_class.get(r.asset_class, 0.0) + r.weight_pct

    snap = Snapshot(
        as_of=(as_of or datetime.now(timezone.utc)).isoformat(timespec="seconds"),
        account_number=str(account.account_number or ""),
        status=enum_text(account.status),
        equity=equity,
        last_equity=last_equity,
        day_pl=equity - last_equity,
        day_pl_pct=(equity - last_equity) / last_equity * 100 if last_equity else 0.0,
        cash=num(account.cash),
        buying_power=num(account.buying_power),
        long_market_value=long_mv,
        short_market_value=short_mv,
        gross_exposure_pct=(long_mv + abs(short_mv)) / equity * 100 if equity else 0.0,
        net_exposure_pct=(long_mv - abs(short_mv)) / equity * 100 if equity else 0.0,
        maintenance_margin=num(account.maintenance_margin),
        positions=rows,
        by_asset_class=dict(sorted(by_class.items(), key=lambda kv: kv[1], reverse=True)),
        top_position_pct=rows[0].weight_pct if rows else 0.0,
        top5_pct=sum(r.weight_pct for r in rows[:5]),
        orders=[to_order_row(o) for o in orders],
    )
    snap.flags = risk_flags(snap, account, max_weight_pct)
    return snap


def risk_flags(snap: Snapshot, account: Any, max_weight_pct: float) -> list[str]:
    """Simple, explainable checks. These are prompts to look closer, not a risk model.

    There is no pattern-day-trader check: Alpaca dropped pattern_day_trader and
    daytrade_count from account responses on 2026-07-06 with the FINRA
    intraday-margin migration, and alpaca-py marks them deprecated.
    """
    flags = []
    for r in snap.positions:
        if r.weight_pct > max_weight_pct:
            flags.append(f"{r.symbol} is {r.weight_pct:.1f}% of equity (limit {max_weight_pct:.0f}%)")
    if snap.gross_exposure_pct > 100:
        flags.append(f"Gross exposure is {snap.gross_exposure_pct:.0f}% of equity, so the account is using margin")
    if snap.cash < 0:
        flags.append(f"Cash is negative ({money(snap.cash)}), so the account is borrowing")
    if snap.equity and snap.maintenance_margin / snap.equity > 0.5:
        flags.append("Maintenance margin is more than half of equity")
    for attr in ("trading_blocked", "account_blocked", "trade_suspended_by_user"):
        if getattr(account, attr, False):
            flags.append(f"Account has {attr.replace('_', ' ')}")
    rejected = [o for o in snap.orders if o.status in ("rejected", "expired")]
    if rejected:
        flags.append(f"{len(rejected)} of the last {len(snap.orders)} orders were rejected or expired")
    return flags


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------


def money(x: float) -> str:
    sign = "-" if x < 0 else ""
    return f"{sign}${abs(x):,.2f}"


def pct(x: float) -> str:
    return f"{x:+.2f}%"


def render_text(s: Snapshot) -> str:
    out = []
    out.append(f"Alpaca paper account {s.account_number}  ({s.status})   as of {s.as_of}")
    out.append("")
    out.append(f"  Equity          {money(s.equity):>16}")
    out.append(f"  Day P&L         {money(s.day_pl):>16}   {pct(s.day_pl_pct)}")
    out.append(f"  Cash            {money(s.cash):>16}")
    out.append(f"  Buying power    {money(s.buying_power):>16}")
    out.append(f"  Long MV         {money(s.long_market_value):>16}")
    out.append(f"  Short MV        {money(s.short_market_value):>16}")
    out.append(f"  Gross / net     {s.gross_exposure_pct:>9.1f}% / {s.net_exposure_pct:.1f}% of equity")
    out.append("")

    if s.positions:
        out.append(f"Positions ({len(s.positions)})")
        header = f"  {'Symbol':<10}{'Side':<6}{'Qty':>12}{'Avg entry':>12}{'Price':>12}{'Mkt value':>15}{'Weight':>8}{'Unrl P&L':>14}{'P&L %':>9}{'Today':>9}"
        out.append(header)
        out.append("  " + "-" * (len(header) - 2))
        for r in s.positions:
            out.append(
                f"  {r.symbol:<10}{r.side:<6}{r.qty:>12,.4g}{r.avg_entry:>12,.2f}{r.price:>12,.2f}"
                f"{money(r.market_value):>15}{r.weight_pct:>7.1f}%{money(r.unrealized_pl):>14}"
                f"{pct(r.unrealized_pl_pct):>9}{pct(r.change_today_pct):>9}"
            )
        out.append("")
        out.append(f"Concentration   top position {s.top_position_pct:.1f}%   top 5 {s.top5_pct:.1f}%")
        mix = "   ".join(f"{k} {v:.1f}%" for k, v in s.by_asset_class.items())
        out.append(f"Asset classes   {mix}")
    else:
        out.append("No open positions.")
    out.append("")

    if s.orders:
        out.append(f"Recent closed orders ({len(s.orders)})")
        out.append(f"  {'Submitted (UTC)':<20}{'Symbol':<10}{'Side':<6}{'Type':<8}{'Qty':>10}{'Filled':>10}{'Avg fill':>12}{'Status':>12}")
        for o in s.orders:
            out.append(
                f"  {o.submitted_at[:19].replace('T', ' '):<20}{o.symbol:<10}{o.side:<6}{o.order_type:<8}"
                f"{o.qty:>10,.4g}{o.filled_qty:>10,.4g}{o.filled_avg_price:>12,.2f}{o.status:>12}"
            )
        out.append("")

    out.append("Flags")
    out.extend(f"  ! {f}" for f in s.flags) if s.flags else out.append("  none")
    return "\n".join(out)


# --------------------------------------------------------------------------
# API access
# --------------------------------------------------------------------------


def fetch(order_limit: int):
    """Read the account, positions and recent closed orders from the paper API."""
    from alpaca.trading.client import TradingClient
    from alpaca.trading.enums import QueryOrderStatus
    from alpaca.trading.requests import GetOrdersRequest

    key = os.getenv("APCA_API_KEY_ID")
    secret = os.getenv("APCA_API_SECRET_KEY")
    if not key or not secret:
        sys.exit("Missing APCA_API_KEY_ID / APCA_API_SECRET_KEY. Copy .env.example to .env and add your paper keys.")

    # paper=True is hard-coded on purpose: this tool never touches a live account.
    client = TradingClient(key, secret, paper=True)
    account = client.get_account()
    positions = client.get_all_positions()
    orders = []
    if order_limit > 0:
        orders = client.get_orders(GetOrdersRequest(status=QueryOrderStatus.CLOSED, limit=order_limit))
    return account, positions, orders


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only snapshot of an Alpaca paper trading account.")
    parser.add_argument("--orders", type=int, default=10, help="number of recent closed orders to show (0 to skip)")
    parser.add_argument("--max-weight", type=float, default=20.0, help="flag positions above this %% of equity")
    parser.add_argument("--json", action="store_true", help="print JSON instead of the text report")
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass  # env vars can still be set in the shell

    account, positions, orders = fetch(args.orders)
    snap = build_snapshot(account, positions, orders, max_weight_pct=args.max_weight)
    print(json.dumps(asdict(snap), indent=2) if args.json else render_text(snap))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
