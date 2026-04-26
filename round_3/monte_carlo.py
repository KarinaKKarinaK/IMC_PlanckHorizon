#!/usr/bin/env python3
"""
monte_carlo.py — Monte Carlo backtester for IMC Round 3 strategy.

Simulates many possible Day 3 market scenarios with random starting conditions,
price paths, and volatility regimes. Tests strategy robustness beyond the 3
historical days.

Calibrated from historical data:
  Hydrogel:    mean=9991, std=32/tick, ACF(1)=-0.5 (strong mean-reversion)
  Velvetfruit: mean=5250, drift=0.0017/tick, vol=21.5/tick
  Spreads:     Hydrogel=15.7, Velvetfruit=5.0, VEV_5300=2.1, VEV_5400=1.4

Usage:
    python monte_carlo.py [--runs N] [--seed S]

Output:
    Per-scenario PnL + summary statistics (mean, std, 5th/95th percentile)
"""
import argparse
import importlib.util
import json
import math
import random
import statistics
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Market calibration (from historical data)
# ---------------------------------------------------------------------------
HG_MEAN       = 9991.0    # hydrogel long-run mean
HG_STD        = 31.94     # hydrogel price std
HG_TICK_VOL   = 38.06     # per-tick change std (for OU process)
HG_ACF1       = -0.500    # strong mean-reversion
HG_SPREAD     = 15.7      # typical bid-ask spread
HG_DEPTH      = 20        # units available at best bid/ask

VF_MEAN       = 5250.0    # velvetfruit base level
VF_DRIFT      = 0.0017    # per-tick drift (upward bias historically)
VF_TICK_VOL   = 21.49     # per-tick change std
VF_SPREAD     = 5.0       # typical bid-ask spread
VF_DEPTH      = 15

VEV_SPREADS = {
    "VEV_4000": 4.0, "VEV_4500": 4.0, "VEV_5000": 3.0,
    "VEV_5100": 2.5, "VEV_5200": 2.5, "VEV_5300": 2.1,
    "VEV_5400": 1.4, "VEV_5500": 1.2, "VEV_6000": 1.0, "VEV_6500": 1.0,
}
VEV_DEPTH = 8

COMPETITION_TICKS = 1000   # 99,900 / 100 = ~1000 ticks
TICK_SIZE        = 100     # timestamp step

POSITION_LIMITS = {
    "HYDROGEL_PACK": 200, "VELVETFRUIT_EXTRACT": 200,
    **{f"VEV_{k}": 300 for k in [4000,4500,5000,5100,5200,5300,5400,5500,6000,6500]},
}

VOUCHER_STRIKES = {
    "VEV_4000": 4000, "VEV_4500": 4500, "VEV_5000": 5000,
    "VEV_5100": 5100, "VEV_5200": 5200, "VEV_5300": 5300,
    "VEV_5400": 5400, "VEV_5500": 5500, "VEV_6000": 6000, "VEV_6500": 6500,
}


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------
class Order:
    def __init__(self, symbol, price, quantity):
        self.symbol = symbol; self.price = int(price); self.quantity = int(quantity)

class OrderDepth:
    def __init__(self): self.buy_orders = {}; self.sell_orders = {}

class TradingState:
    def __init__(self, ts, od, pos, td=""):
        self.timestamp = ts; self.order_depths = od
        self.position = pos; self.traderData = td


# ---------------------------------------------------------------------------
# Price simulation (Ornstein-Uhlenbeck for hydrogel, trending GBM for velvet)
# ---------------------------------------------------------------------------
def norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))

def bs_call(spot, strike, t, vol):
    if t <= 0 or vol <= 0: return max(0.0, spot - strike)
    sqrt_t = math.sqrt(t)
    d1 = (math.log(spot / strike) + 0.5*vol*vol*t) / (vol*sqrt_t)
    d2 = d1 - vol*sqrt_t
    return spot * norm_cdf(d1) - strike * norm_cdf(d2)

def simulate_scenario(rng, hg_start=None, vf_start=None, hg_mu=None,
                      vf_drift=None, hg_vol_mult=1.0, vf_vol_mult=1.0):
    """Simulate one complete competition run. Returns (pnl_by_product, total_pnl)."""

    # Sample starting conditions if not specified
    hg_start = hg_start or rng.gauss(HG_MEAN, HG_STD * 0.5)
    hg_mu    = hg_mu    or rng.gauss(HG_MEAN, HG_STD * 0.3)
    vf_start = vf_start or rng.gauss(VF_MEAN, VF_TICK_VOL * 5)
    vf_drift = vf_drift if vf_drift is not None else rng.gauss(VF_DRIFT, VF_DRIFT * 3)

    hg_tick_vol = HG_TICK_VOL * hg_vol_mult
    vf_tick_vol = VF_TICK_VOL * vf_vol_mult

    # OU mean-reversion speed calibrated from ACF(1)=-0.5
    # ACF(1) = exp(-kappa * dt) => for dt=1, kappa = -ln(0.5) = 0.693
    kappa = 0.3  # softer reversion to avoid extreme swings

    hg_price = hg_start
    vf_price = vf_start
    vf_prev  = vf_start

    prices_by_tick = []
    for t in range(COMPETITION_TICKS):
        # Hydrogel: OU process
        hg_shock = rng.gauss(0, hg_tick_vol)
        hg_price = hg_price + kappa * (hg_mu - hg_price) + hg_shock
        hg_price = max(9500, min(10500, hg_price))  # hard bounds

        # Velvetfruit: trending random walk
        vf_shock = rng.gauss(0, vf_tick_vol)
        vf_change = vf_drift + vf_shock
        vf_prev = vf_price
        vf_price = vf_price + vf_change
        vf_price = max(4800, min(5800, vf_price))

        prices_by_tick.append((hg_price, vf_price))

    return prices_by_tick, hg_start, hg_mu, vf_start, vf_drift


def build_book(mid, spread, depth, rng, is_neg_vol=False):
    """Build a synthetic order book around a mid price."""
    half = spread / 2
    # Add some noise to spread
    noise = rng.gauss(0, spread * 0.1)
    bid = int(round(mid - half + noise))
    ask = int(round(mid + half + noise))
    if ask <= bid: ask = bid + 1

    book = OrderDepth()
    # 3 levels of depth, each with random volume
    for i in range(3):
        bid_p = bid - i
        ask_p = ask + i
        vol = max(1, int(rng.gauss(depth, depth * 0.3)))
        book.buy_orders[bid_p] = book.buy_orders.get(bid_p, 0) + vol
        book.sell_orders[ask_p] = book.sell_orders.get(ask_p, 0) - vol  # negative convention
    return book, bid, ask


def vev_fair_and_book(vf_price, strike, symbol, tick, rng):
    """Compute VEV option fair value and synthetic book."""
    # TTE decreases from 5 days to ~4.9 days over 100K ticks
    tte = max(1/365, (5.0 - tick / 10000) / 365)
    # Market uses ~30% implied vol (vs our model's ~23%)
    # This systematic overpricing is our edge
    market_vol = rng.gauss(0.295, 0.015)
    market_mid = bs_call(vf_price, strike, tte, max(0.1, market_vol))

    spread = VEV_SPREADS.get(symbol, 2.0) * rng.gauss(1.0, 0.15)
    half = max(0.5, spread / 2)
    bid = max(0, market_mid - half)
    ask = market_mid + half

    book = OrderDepth()
    vol = max(1, int(rng.gauss(VEV_DEPTH, 3)))
    book.buy_orders[int(round(bid))] = vol
    book.sell_orders[int(math.ceil(ask))] = -vol
    return book


# ---------------------------------------------------------------------------
# Order matching
# ---------------------------------------------------------------------------
def fill_orders(orders, depth, position, realized):
    for o in orders:
        sym = o.symbol; price = o.price; qty = o.quantity
        limit = POSITION_LIMITS.get(sym, 200)
        pos = position.get(sym, 0)
        if qty > 0:
            rem = min(qty, limit - pos)
            for ap in sorted(depth.sell_orders):
                if ap > price or rem <= 0: break
                fill = min(rem, -depth.sell_orders[ap])
                if fill <= 0: continue
                realized[sym] = realized.get(sym, 0) - fill * ap
                pos += fill; rem -= fill
        elif qty < 0:
            rem = min(-qty, limit + pos)
            for bp in sorted(depth.buy_orders, reverse=True):
                if bp < price or rem <= 0: break
                fill = min(rem, depth.buy_orders[bp])
                if fill <= 0: continue
                realized[sym] = realized.get(sym, 0) + fill * bp
                pos -= fill; rem -= fill
        position[sym] = pos


# ---------------------------------------------------------------------------
# Single simulation run
# ---------------------------------------------------------------------------
def run_simulation(trader, rng, scenario_params=None):
    params = scenario_params or {}
    prices, hg0, hg_mu, vf0, vf_dr = simulate_scenario(rng, **params)

    position = {}
    trader_data = ""
    realized = {}

    for tick, (hg_price, vf_price) in enumerate(prices):
        ts = tick * TICK_SIZE
        order_depths = {}

        # Hydrogel book
        hg_book, hg_bid, hg_ask = build_book(hg_price, HG_SPREAD, HG_DEPTH, rng)
        order_depths["HYDROGEL_PACK"] = hg_book

        # Velvetfruit book
        vf_book, vf_bid, vf_ask = build_book(vf_price, VF_SPREAD, VF_DEPTH, rng)
        order_depths["VELVETFRUIT_EXTRACT"] = vf_book

        # VEV options books
        for sym, strike in VOUCHER_STRIKES.items():
            order_depths[sym] = vev_fair_and_book(vf_price, strike, sym, tick, rng)

        state = TradingState(ts, order_depths, dict(position), trader_data)
        try:
            result, _, new_td = trader.run(state)
            trader_data = new_td or trader_data
        except Exception:
            result = {}

        for sym, orders in result.items():
            if sym in order_depths:
                fill_orders(orders, order_depths[sym], position, realized)

    # Mark-to-market at end
    last_hg, last_vf = prices[-1]
    pnl = dict(realized)
    for sym, pos in position.items():
        if pos == 0: continue
        if sym == "HYDROGEL_PACK":
            pnl[sym] = pnl.get(sym, 0) + pos * last_hg
        elif sym == "VELVETFRUIT_EXTRACT":
            pnl[sym] = pnl.get(sym, 0) + pos * last_vf
        elif sym in VOUCHER_STRIKES:
            strike = VOUCHER_STRIKES[sym]
            tte = max(1/365, (5.0 - (COMPETITION_TICKS-1)/10000)/365)
            # Mark at model fair value (hidden fair value at end)
            fair = bs_call(last_vf, strike, tte, 0.231)
            pnl[sym] = pnl.get(sym, 0) + pos * fair

    total = sum(pnl.values())
    return total, pnl, hg0, hg_mu, vf0, vf_dr


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------
def load_trader():
    path = Path(__file__).parent / "trader copy.py"
    spec = importlib.util.spec_from_file_location("tm", path)
    mod = importlib.util.module_from_spec(spec)
    mod.__dict__.update({"Order": Order, "OrderDepth": OrderDepth, "TradingState": TradingState})
    spec.loader.exec_module(mod)
    return mod.Trader()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=200, help="Monte Carlo runs")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--stress", action="store_true", help="Include stress scenarios")
    args = parser.parse_args()

    trader = load_trader()
    rng = random.Random(args.seed)
    results = []

    print(f"Running {args.runs} Monte Carlo simulations...")
    print(f"{'Run':>4}  {'PnL':>10}  {'HG_start':>9}  {'HG_mu':>7}  {'VF_start':>9}  {'VF_drift':>9}")
    print("-" * 65)

    for i in range(args.runs):
        # Random scenario
        total, pnl_by, hg0, hg_mu, vf0, vf_dr = run_simulation(trader, rng)
        results.append(total)
        if i < 20 or total < 0 or (i % 20 == 0):
            print(f"{i+1:>4}  {total:>10,.0f}  {hg0:>9.1f}  {hg_mu:>7.1f}  {vf0:>9.1f}  {vf_dr:>9.4f}")

    if args.stress:
        print("\n--- STRESS SCENARIOS ---")
        stress = [
            {"hg_start": 10100, "hg_mu": 10100, "vf_start": 5400, "vf_drift": 0.05},
            {"hg_start": 9800,  "hg_mu": 9800,  "vf_start": 5100, "vf_drift": -0.05},
            {"hg_start": 9950,  "hg_mu": 9950,  "vf_start": 5250, "vf_drift": 0.0, "hg_vol_mult": 2.0},
            {"hg_start": 9950,  "hg_mu": 9950,  "vf_start": 5250, "vf_drift": 0.0, "vf_vol_mult": 2.0},
        ]
        labels = ["HG high (10100)", "HG low (9800)", "HG 2x vol", "VF 2x vol"]
        for label, params in zip(labels, stress):
            total, _, hg0, hg_mu, vf0, vf_dr = run_simulation(trader, rng, params)
            print(f"  {label:25s}: PnL = {total:>10,.0f}")

    # Statistics
    results.sort()
    mean_pnl = statistics.mean(results)
    std_pnl  = statistics.stdev(results)
    pct5     = results[int(len(results) * 0.05)]
    pct25    = results[int(len(results) * 0.25)]
    pct75    = results[int(len(results) * 0.75)]
    pct95    = results[int(len(results) * 0.95)]
    n_neg    = sum(1 for r in results if r < 0)

    print(f"\n{'='*55}")
    print(f"MONTE CARLO RESULTS ({args.runs} runs, seed={args.seed})")
    print(f"{'='*55}")
    print(f"  Mean PnL:          {mean_pnl:>12,.0f}")
    print(f"  Std Dev:           {std_pnl:>12,.0f}")
    print(f"  Sharpe (approx):   {mean_pnl/std_pnl:>12.2f}")
    print(f"  5th percentile:    {pct5:>12,.0f}  (worst 5%)")
    print(f"  25th percentile:   {pct25:>12,.0f}")
    print(f"  75th percentile:   {pct75:>12,.0f}")
    print(f"  95th percentile:   {pct95:>12,.0f}  (best 5%)")
    print(f"  Min:               {results[0]:>12,.0f}")
    print(f"  Max:               {results[-1]:>12,.0f}")
    print(f"  % negative runs:   {100*n_neg/len(results):>11.1f}%")
    print(f"  Median:            {results[len(results)//2]:>12,.0f}")

    # Histogram
    print(f"\n  PnL Distribution:")
    buckets = [-50000,-30000,-10000,0,10000,30000,50000,70000,100000]
    for i in range(len(buckets)-1):
        lo, hi = buckets[i], buckets[i+1]
        count = sum(1 for r in results if lo <= r < hi)
        bar = "█" * int(count * 40 / len(results))
        print(f"  [{lo:>7,.0f},{hi:>7,.0f}): {bar} {count}")

    print(f"\npnl_mean: {mean_pnl:.2f}")
    print(f"pnl_p5:   {pct5:.2f}")


if __name__ == "__main__":
    main()
