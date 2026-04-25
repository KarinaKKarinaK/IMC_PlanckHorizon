#!/usr/bin/env python3
"""
backtest.py — unified evaluation harness for ALL rounds (1 + 3).
DO NOT MODIFY.

Round 1 products: INTARIAN_PEPPER_ROOT, ASH_COATED_OSMIUM (days -2, -1, 0)
Round 3 products: HYDROGEL_PACK, VELVETFRUIT_EXTRACT, VEV_* (days 0, 1, 2)
Both are tested over timestamps 0-99900 (first 10% of a 1M-timestamp day).

Usage:  python backtest.py
Output: pnl: 1234.56   (grep-able metric, higher is better)
"""
import csv
import importlib.util
import sys
from collections import defaultdict
from pathlib import Path

R3_DATA = Path(__file__).parent / "ROUND_3"
R1_DATA = Path(__file__).parent.parent / "ROUND1_Dataset"
COMPETITION_MAX_TS = 999_900

POSITION_LIMITS: dict[str, int] = {
    "HYDROGEL_PACK": 200,
    "VELVETFRUIT_EXTRACT": 200,
    "INTARIAN_PEPPER_ROOT": 80,
    "ASH_COATED_OSMIUM": 80,
    **{f"VEV_{k}": 300 for k in [4000, 4500, 5000, 5100, 5200, 5300, 5400, 5500, 6000, 6500]},
}


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------

class Order:
    def __init__(self, symbol: str, price: int, quantity: int) -> None:
        self.symbol = symbol
        self.price = int(price)
        self.quantity = int(quantity)


class OrderDepth:
    def __init__(self) -> None:
        self.buy_orders: dict[int, int] = {}
        self.sell_orders: dict[int, int] = {}


class TradingState:
    def __init__(self, timestamp, order_depths, position, traderData=""):
        self.timestamp = timestamp
        self.order_depths = order_depths
        self.position = position
        self.traderData = traderData


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------

def load_trader():
    path = Path(__file__).parent / "trader copy.py"
    spec = importlib.util.spec_from_file_location("trader_mod", path)
    mod = importlib.util.module_from_spec(spec)
    mod.__dict__.update({"Order": Order, "OrderDepth": OrderDepth, "TradingState": TradingState})
    spec.loader.exec_module(mod)
    return mod.Trader()


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

def load_prices(path: Path, day_label) -> dict[int, dict]:
    by_ts: dict[int, dict] = defaultdict(dict)
    with open(path) as f:
        reader = csv.DictReader(f, delimiter=";")
        for row in reader:
            ts = int(row["timestamp"])
            if ts > COMPETITION_MAX_TS:
                continue
            product = row["product"]
            bids_p, bids_v, asks_p, asks_v = [], [], [], []
            for i in range(1, 4):
                bp = row.get(f"bid_price_{i}", "").strip()
                bv = row.get(f"bid_volume_{i}", "").strip()
                ap = row.get(f"ask_price_{i}", "").strip()
                av = row.get(f"ask_volume_{i}", "").strip()
                if bp and bv:
                    bids_p.append(int(float(bp)))
                    bids_v.append(int(float(bv)))
                if ap and av:
                    asks_p.append(int(float(ap)))
                    asks_v.append(int(float(av)))
            mid_str = row.get("mid_price", "").strip()
            mid = float(mid_str) if mid_str else None
            by_ts[ts][product] = dict(bids_p=bids_p, bids_v=bids_v,
                                       asks_p=asks_p, asks_v=asks_v, mid=mid)
    return dict(by_ts)


def build_depth(pdata: dict) -> OrderDepth:
    depth = OrderDepth()
    for p, v in zip(pdata["bids_p"], pdata["bids_v"]):
        depth.buy_orders[p] = depth.buy_orders.get(p, 0) + v
    for p, v in zip(pdata["asks_p"], pdata["asks_v"]):
        depth.sell_orders[p] = depth.sell_orders.get(p, 0) - abs(v)
    return depth


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------

def fill_orders(orders, depth: OrderDepth, position: dict, realized: list) -> None:
    for order in orders:
        sym = order.symbol
        price = order.price
        qty = order.quantity
        limit = POSITION_LIMITS.get(sym, 200)
        pos = position.get(sym, 0)
        if qty > 0:
            remaining = min(qty, limit - pos)
            for ask_p in sorted(depth.sell_orders):
                if ask_p > price or remaining <= 0:
                    break
                avail = -depth.sell_orders[ask_p]
                fill = min(remaining, avail)
                if fill <= 0:
                    continue
                realized[0] -= fill * ask_p
                pos += fill
                remaining -= fill
        elif qty < 0:
            remaining = min(-qty, limit + pos)
            for bid_p in sorted(depth.buy_orders, reverse=True):
                if bid_p < price or remaining <= 0:
                    break
                avail = depth.buy_orders[bid_p]
                fill = min(remaining, avail)
                if fill <= 0:
                    continue
                realized[0] += fill * bid_p
                pos -= fill
                remaining -= fill
        position[sym] = pos


# ---------------------------------------------------------------------------
# Single sim run
# ---------------------------------------------------------------------------

def run_sim(trader, day_files: list[Path], label: str) -> float:
    """Merge multiple day files into one combined price feed and simulate."""
    # Merge all files' data into one by_ts dict (products don't overlap across rounds)
    merged: dict[int, dict] = defaultdict(dict)
    for path in day_files:
        day_data = load_prices(path, label)
        for ts, products in day_data.items():
            merged[ts].update(products)

    timestamps = sorted(merged)
    position: dict[str, int] = {}
    trader_data = ""
    realized = [0.0]

    for ts in timestamps:
        ts_data = merged[ts]
        order_depths = {prod: build_depth(pd) for prod, pd in ts_data.items()}
        state = TradingState(ts, order_depths, dict(position), trader_data)
        try:
            result, _conv, new_td = trader.run(state)
            trader_data = new_td or trader_data
        except Exception:
            result = {}
        for sym, orders in result.items():
            if sym in order_depths:
                fill_orders(orders, order_depths[sym], position, realized)

    last_ts = timestamps[-1]
    last_data = merged[last_ts]
    pnl = realized[0]
    for sym, pos in position.items():
        if pos != 0 and sym in last_data and last_data[sym]["mid"] is not None:
            pnl += pos * last_data[sym]["mid"]
    return pnl


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    try:
        trader = load_trader()
    except Exception as exc:
        print(f"ERROR loading trader: {exc}", file=sys.stderr)
        print("pnl: 0.00")
        sys.exit(1)

    total = 0.0
    # Pair up Round 1 and Round 3 days by index
    r1_days = [
        R1_DATA / "prices_round_1_day_-2.csv",
        R1_DATA / "prices_round_1_day_-1.csv",
        R1_DATA / "prices_round_1_day_0.csv",
    ]
    r3_days = [
        R3_DATA / "prices_round_3_day_0.csv",
        R3_DATA / "prices_round_3_day_1.csv",
        R3_DATA / "prices_round_3_day_2.csv",
    ]

    for i, (r1, r3) in enumerate(zip(r1_days, r3_days)):
        try:
            pnl = run_sim(trader, [r1, r3], f"day_{i}")
        except Exception as exc:
            print(f"ERROR day {i}: {exc}", file=sys.stderr)
            pnl = 0.0
        print(f"day_{i}_pnl: {pnl:.2f}")
        total += pnl

    avg = total / 3
    print(f"avg_pnl: {avg:.2f}")
    print(f"pnl: {avg:.2f}")


if __name__ == "__main__":
    main()
