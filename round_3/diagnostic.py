#!/usr/bin/env python3
"""Diagnostic backtest - breaks down PNL by product and prints trade counts."""
import csv
import importlib.util
import sys
from collections import defaultdict
from pathlib import Path

R3_DATA = Path(__file__).parent / "ROUND_3"
COMPETITION_MAX_TS = 99_900

POSITION_LIMITS = {
    "HYDROGEL_PACK": 200,
    "VELVETFRUIT_EXTRACT": 200,
    "INTARIAN_PEPPER_ROOT": 80,
    "ASH_COATED_OSMIUM": 80,
    **{f"VEV_{k}": 300 for k in [4000, 4500, 5000, 5100, 5200, 5300, 5400, 5500, 6000, 6500]},
}

class Order:
    def __init__(self, symbol, price, quantity):
        self.symbol = symbol
        self.price = int(price)
        self.quantity = int(quantity)

class OrderDepth:
    def __init__(self):
        self.buy_orders = {}
        self.sell_orders = {}

class TradingState:
    def __init__(self, timestamp, order_depths, position, traderData=""):
        self.timestamp = timestamp
        self.order_depths = order_depths
        self.position = position
        self.traderData = traderData

def load_trader():
    path = Path(__file__).parent / "trader copy.py"
    spec = importlib.util.spec_from_file_location("trader_mod", path)
    mod = importlib.util.module_from_spec(spec)
    mod.__dict__.update({"Order": Order, "OrderDepth": OrderDepth, "TradingState": TradingState})
    spec.loader.exec_module(mod)
    return mod.Trader()

def load_prices(path):
    by_ts = defaultdict(dict)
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
            by_ts[ts][product] = dict(bids_p=bids_p, bids_v=bids_v, asks_p=asks_p, asks_v=asks_v, mid=mid)
    return dict(by_ts)

def build_depth(pdata):
    depth = OrderDepth()
    for p, v in zip(pdata["bids_p"], pdata["bids_v"]):
        depth.buy_orders[p] = depth.buy_orders.get(p, 0) + v
    for p, v in zip(pdata["asks_p"], pdata["asks_v"]):
        depth.sell_orders[p] = depth.sell_orders.get(p, 0) - abs(v)
    return depth

def fill_orders_diag(orders, depth, position, realized_by_sym, trade_counts):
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
                realized_by_sym[sym] -= fill * ask_p
                trade_counts[sym] = trade_counts.get(sym, 0) + fill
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
                realized_by_sym[sym] += fill * bid_p
                trade_counts[sym] = trade_counts.get(sym, 0) + fill
                pos -= fill
                remaining -= fill
        position[sym] = pos

def run_diagnostic(trader, day_file, day_label):
    merged = load_prices(day_file)
    timestamps = sorted(merged)
    position = {}
    trader_data = ""
    realized_by_sym = defaultdict(float)
    trade_counts = {}

    for ts in timestamps:
        ts_data = merged[ts]
        order_depths = {prod: build_depth(pd) for prod, pd in ts_data.items()}
        state = TradingState(ts, order_depths, dict(position), trader_data)
        try:
            result, _conv, new_td = trader.run(state)
            trader_data = new_td or trader_data
        except Exception as e:
            result = {}
        for sym, orders in result.items():
            if sym in order_depths:
                fill_orders_diag(orders, order_depths[sym], position, realized_by_sym, trade_counts)

    last_data = merged[timestamps[-1]]
    pnl_by_sym = {}
    for sym in set(list(realized_by_sym.keys()) + list(position.keys())):
        pnl = realized_by_sym.get(sym, 0)
        pos = position.get(sym, 0)
        if pos != 0 and sym in last_data and last_data[sym]["mid"] is not None:
            pnl += pos * last_data[sym]["mid"]
        pnl_by_sym[sym] = pnl

    print(f"\n=== {day_label} ===")
    total = 0
    for sym in sorted(pnl_by_sym.keys()):
        pnl = pnl_by_sym[sym]
        trades = trade_counts.get(sym, 0)
        pos = position.get(sym, 0)
        print(f"  {sym:25s}  pnl={pnl:10.2f}  trades={trades:5d}  final_pos={pos:4d}")
        total += pnl
    print(f"  {'TOTAL':25s}  pnl={total:10.2f}")
    return total

def main():
    trader = load_trader()
    total = 0
    for i in range(3):
        path = R3_DATA / f"prices_round_3_day_{i}.csv"
        pnl = run_diagnostic(trader, path, f"Day {i}")
        total += pnl
    print(f"\navg_pnl: {total/3:.2f}")

if __name__ == "__main__":
    main()
