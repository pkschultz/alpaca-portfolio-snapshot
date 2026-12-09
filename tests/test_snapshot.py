"""Offline tests, no keys or network needed."""

import json
from datetime import datetime, timezone

from alpaca.trading.models import Order, Position, TradeAccount

from snapshot import build_snapshot, render_text

ACCOUNT = {
    "id": "a1b2c3d4-0000-0000-0000-000000000000",
    "account_number": "PA0000TEST",
    "status": "ACTIVE",
    "crypto_status": "ACTIVE",
    "currency": "USD",
    "buying_power": "150000",
    "regt_buying_power": "150000",
    "non_marginable_buying_power": "50000",
    "cash": "40000",
    "accrued_fees": "0",
    "portfolio_value": "100000",
    "trading_blocked": False,
    "transfers_blocked": False,
    "account_blocked": False,
    "created_at": "2026-11-01T00:00:00Z",
    "trade_suspended_by_user": False,
    "multiplier": "2",
    "shorting_enabled": True,
    "equity": "100000",
    "last_equity": "99000",
    "long_market_value": "70000",
    "short_market_value": "-10000",
    "initial_margin": "40000",
    "maintenance_margin": "24000",
    "last_maintenance_margin": "24000",
    "sma": "0",
}


def position(symbol, qty, entry, price, side="long", asset_class="us_equity", change=0.01):
    mv = qty * price
    return {
        "asset_id": "00000000-0000-0000-0000-000000000001",
        "symbol": symbol,
        "exchange": "NASDAQ",
        "asset_class": asset_class,
        "avg_entry_price": str(entry),
        "qty": str(qty),
        "side": side,
        "market_value": str(mv),
        "cost_basis": str(qty * entry),
        "unrealized_pl": str(mv - qty * entry),
        "unrealized_plpc": str((price - entry) / entry if side == "long" else (entry - price) / entry),
        "unrealized_intraday_pl": "0",
        "unrealized_intraday_plpc": "0",
        "current_price": str(price),
        "lastday_price": str(price),
        "change_today": str(change),
    }


POSITIONS = [
    position("AAPL", 100, 200, 250),   # 25% of equity, over the 20% default
    position("MSFT", 50, 400, 450),    # $22,500
    position("SPY", 40, 550, 562.5),   # $22,500
    position("TSLA", -40, 260, 250, side="short"),  # -$10,000
]

ORDER = {
    "id": "00000000-0000-0000-0000-0000000000aa",
    "client_order_id": "test-1",
    "created_at": "2026-12-08T14:30:00Z",
    "updated_at": "2026-12-08T14:30:01Z",
    "submitted_at": "2026-12-08T14:30:00Z",
    "filled_at": "2026-12-08T14:30:01Z",
    "asset_id": "00000000-0000-0000-0000-000000000001",
    "symbol": "AAPL",
    "asset_class": "us_equity",
    "qty": "100",
    "filled_qty": "100",
    "filled_avg_price": "200.00",
    "order_class": "simple",
    "order_type": "limit",
    "type": "limit",
    "side": "buy",
    "time_in_force": "day",
    "limit_price": "200.05",
    "status": "filled",
    "extended_hours": False,
}


def make(orders=()):
    return build_snapshot(
        TradeAccount(**ACCOUNT),
        [Position(**p) for p in POSITIONS],
        [Order(**o) for o in orders],
        as_of=datetime(2026, 12, 9, tzinfo=timezone.utc),
    )


def test_account_math():
    s = make()
    assert s.day_pl == 1000
    assert round(s.day_pl_pct, 4) == round(1000 / 99000 * 100, 4)
    assert s.gross_exposure_pct == 80.0   # (70k + 10k) / 100k
    assert s.net_exposure_pct == 60.0     # (70k - 10k) / 100k


def test_positions_sorted_and_weighted():
    s = make()
    assert [p.symbol for p in s.positions][0] == "AAPL"
    assert s.positions[0].weight_pct == 25.0
    assert s.top_position_pct == 25.0
    assert s.top5_pct == 80.0
    assert s.by_asset_class == {"us_equity": 80.0}


def test_short_position_weight_uses_absolute_value():
    s = make()
    tsla = next(p for p in s.positions if p.symbol == "TSLA")
    assert tsla.side == "short"
    assert tsla.weight_pct == 10.0


def test_concentration_flag():
    s = make()
    assert any("AAPL is 25.0% of equity" in f for f in s.flags)
    assert not any("TSLA" in f for f in s.flags)  # 10% short, under the limit


def test_rejected_orders_flag():
    rejected = dict(ORDER, id="00000000-0000-0000-0000-0000000000bb", status="rejected", filled_qty="0", filled_avg_price=None)
    s = make([ORDER, rejected])
    assert s.orders[0].status == "filled"
    assert any("1 of" in f and "rejected" in f for f in s.flags)


def test_text_and_json_render():
    from dataclasses import asdict

    s = make([ORDER])
    text = render_text(s)
    assert "AAPL" in text and "Flags" in text
    json.dumps(asdict(s))  # must be serializable


def test_no_positions():
    s = build_snapshot(TradeAccount(**ACCOUNT), [])
    assert s.positions == []
    assert s.top_position_pct == 0.0
    assert "No open positions." in render_text(s)
