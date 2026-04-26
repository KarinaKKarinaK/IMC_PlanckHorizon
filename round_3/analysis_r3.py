#!/usr/bin/env python3
"""Comprehensive Round 3 data analysis for IMC Prosperity."""

import pandas as pd
import numpy as np
from scipy.stats import norm
import warnings
warnings.filterwarnings('ignore')

DATA_DIR = "/Users/karina/Documents/IMC_PlanckHorizon/round_3/ROUND_3"

# ── Load data ──────────────────────────────────────────────────────────
print("=" * 80)
print("ROUND 3 COMPREHENSIVE DATA ANALYSIS")
print("=" * 80)

prices_all = []
trades_all = []
for day in range(3):
    p = pd.read_csv(f"{DATA_DIR}/prices_round_3_day_{day}.csv", sep=";")
    t = pd.read_csv(f"{DATA_DIR}/trades_round_3_day_{day}.csv", sep=";")
    p['day'] = day
    t['day'] = day
    prices_all.append(p)
    trades_all.append(t)

prices = pd.concat(prices_all, ignore_index=True)
trades = pd.concat(trades_all, ignore_index=True)

# Competition window: timestamps 0–999,900 but backtest only 0–99,900
# Full day is 0–999,900 (10k ticks at 100ms each)
COMP_MAX = 999900
BACKTEST_MAX = 99900

products = sorted(prices['product'].unique())
print(f"\nProducts: {products}")
print(f"Timestamp range: {prices['timestamp'].min()} – {prices['timestamp'].max()}")
print(f"Total price rows: {len(prices):,}")
print(f"Total trade rows: {len(trades):,}")

# ════════════════════════════════════════════════════════════════════════
# 1. PRICE DYNAMICS
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("1. PRICE DYNAMICS PER PRODUCT PER DAY")
print("=" * 80)

for prod in products:
    print(f"\n{'─' * 60}")
    print(f"  {prod}")
    print(f"{'─' * 60}")
    for day in range(3):
        mask = (prices['product'] == prod) & (prices['day'] == day)
        sub = prices.loc[mask, 'mid_price'].dropna()
        if len(sub) == 0:
            continue
        first_10pct = prices.loc[mask & (prices['timestamp'] <= BACKTEST_MAX), 'mid_price'].dropna()
        print(f"  Day {day}: min={sub.min():.2f}  max={sub.max():.2f}  mean={sub.mean():.2f}  "
              f"std={sub.std():.2f}  start={sub.iloc[0]:.2f}  end={sub.iloc[-1]:.2f}")
        if len(first_10pct) > 0:
            print(f"    First 10% (0-99900): min={first_10pct.min():.2f}  max={first_10pct.max():.2f}  "
                  f"mean={first_10pct.mean():.2f}  start={first_10pct.iloc[0]:.2f}  end={first_10pct.iloc[-1]:.2f}")

    # Overall trend
    all_mid = prices.loc[prices['product'] == prod, 'mid_price'].dropna()
    if len(all_mid) > 1:
        autocorr = all_mid.diff().autocorr()
        trend = "TRENDING" if autocorr > 0.05 else ("MEAN-REVERTING" if autocorr < -0.05 else "RANDOM WALK")
        print(f"  Returns autocorrelation: {autocorr:.4f} → {trend}")


# ════════════════════════════════════════════════════════════════════════
# 2. SPREAD ANALYSIS
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("2. SPREAD ANALYSIS")
print("=" * 80)

prices['spread'] = prices['ask_price_1'] - prices['bid_price_1']

for prod in products:
    print(f"\n  {prod}:")
    for day in range(3):
        mask = (prices['product'] == prod) & (prices['day'] == day)
        sp = prices.loc[mask, 'spread'].dropna()
        if len(sp) == 0:
            continue
        # First 10% vs rest
        mask_early = mask & (prices['timestamp'] <= BACKTEST_MAX)
        mask_late = mask & (prices['timestamp'] > BACKTEST_MAX)
        sp_early = prices.loc[mask_early, 'spread'].dropna()
        sp_late = prices.loc[mask_late, 'spread'].dropna()
        print(f"    Day {day}: mean={sp.mean():.2f}  median={sp.median():.1f}  "
              f"early(0-99.9k)={sp_early.mean():.2f}  late(>99.9k)={sp_late.mean():.2f}")


# ════════════════════════════════════════════════════════════════════════
# 3. VELVETFRUIT TREND ANALYSIS
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("3. VELVETFRUIT EXTRACT TRAJECTORY")
print("=" * 80)

for day in range(3):
    vf = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day)].copy()
    vf = vf.sort_values('timestamp')
    mid = vf['mid_price']

    # Break into time chunks
    chunks = [(0, 10000), (10000, 50000), (50000, 100000), (100000, 500000), (500000, 1000000)]
    print(f"\n  Day {day}:")
    for t0, t1 in chunks:
        chunk = vf[(vf['timestamp'] >= t0) & (vf['timestamp'] < t1)]['mid_price']
        if len(chunk) < 2:
            continue
        ret = (chunk.iloc[-1] - chunk.iloc[0]) / chunk.iloc[0] * 100
        print(f"    [{t0:>7d}-{t1:>7d}): start={chunk.iloc[0]:.1f}  end={chunk.iloc[-1]:.1f}  "
              f"return={ret:+.3f}%  n={len(chunk)}")

    # Overall
    total_ret = (mid.iloc[-1] - mid.iloc[0]) / mid.iloc[0] * 100
    print(f"    FULL DAY: start={mid.iloc[0]:.1f}  end={mid.iloc[-1]:.1f}  return={total_ret:+.3f}%")

    # First 10%
    early = vf[vf['timestamp'] <= BACKTEST_MAX]['mid_price']
    if len(early) >= 2:
        early_ret = (early.iloc[-1] - early.iloc[0]) / early.iloc[0] * 100
        print(f"    FIRST 10% (0-99.9k): start={early.iloc[0]:.1f}  end={early.iloc[-1]:.1f}  "
              f"return={early_ret:+.3f}%")

# Per-tick returns
print("\n  VF Return Distribution (per 100ms tick):")
for day in range(3):
    vf = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day)].sort_values('timestamp')
    early = vf[vf['timestamp'] <= BACKTEST_MAX]['mid_price']
    rets = early.diff().dropna()
    print(f"    Day {day} first 10%: mean_tick_ret={rets.mean():.4f}  std={rets.std():.2f}  "
          f"up_pct={100*(rets>0).mean():.1f}%  down_pct={100*(rets<0).mean():.1f}%  flat_pct={100*(rets==0).mean():.1f}%")

# Is VF consistently going up in competition window?
print("\n  VF Monotonic test (is it always going up in first 10%?):")
for day in range(3):
    vf = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day)].sort_values('timestamp')
    early = vf[vf['timestamp'] <= BACKTEST_MAX]['mid_price']
    # Rolling windows
    for window in [10, 50, 100]:
        rolling_ret = early.diff(window).dropna()
        pct_positive = 100 * (rolling_ret > 0).mean()
        print(f"    Day {day}, {window}-tick window: {pct_positive:.1f}% of windows are positive")


# ════════════════════════════════════════════════════════════════════════
# 4. HYDROGEL FAIR VALUE
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("4. HYDROGEL FAIR VALUE ANALYSIS")
print("=" * 80)

for day in range(3):
    hg = prices[(prices['product'] == 'HYDROGEL_PACK') & (prices['day'] == day)].sort_values('timestamp')
    mid = hg['mid_price']
    early = hg[hg['timestamp'] <= BACKTEST_MAX]['mid_price']

    print(f"\n  Day {day}:")
    print(f"    Full day:  mean={mid.mean():.2f}  median={mid.median():.2f}  std={mid.std():.2f}")
    print(f"    First 10%: mean={early.mean():.2f}  median={early.median():.2f}  std={early.std():.2f}")

    # Time-varying fair value (5k tick windows)
    windows = list(range(0, 100001, 10000))
    fairs = []
    for i in range(len(windows)-1):
        chunk = hg[(hg['timestamp'] >= windows[i]) & (hg['timestamp'] < windows[i+1])]['mid_price']
        if len(chunk) > 0:
            fairs.append((windows[i], chunk.mean()))
    print(f"    Time-varying mean (10k windows in first 100k):")
    for ts, fair in fairs:
        print(f"      ts={ts:>6d}: fair={fair:.2f}")

# Cross-day HG
print("\n  HYDROGEL cross-day comparison:")
for day in range(3):
    hg = prices[(prices['product'] == 'HYDROGEL_PACK') & (prices['day'] == day)]
    early = hg[hg['timestamp'] <= BACKTEST_MAX]['mid_price']
    print(f"    Day {day}: mean={early.mean():.2f}  (min={early.min():.2f}, max={early.max():.2f})")


# ════════════════════════════════════════════════════════════════════════
# 5. VOUCHER IMPLIED VOLATILITY & MISPRICING
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("5. VOUCHER IMPLIED VOLATILITY & MISPRICING")
print("=" * 80)

def bs_call(S, K, T, sigma, r=0):
    """Black-Scholes call price."""
    if T <= 0 or sigma <= 0:
        return max(S - K, 0)
    d1 = (np.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))
    d2 = d1 - sigma * np.sqrt(T)
    return S * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)

def implied_vol(market_price, S, K, T, r=0, tol=1e-6, max_iter=100):
    """Newton's method implied volatility."""
    if market_price <= max(S - K, 0):
        return 0.0
    sigma = 0.3  # initial guess
    for _ in range(max_iter):
        price = bs_call(S, K, T, sigma, r)
        d1 = (np.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))
        vega = S * norm.pdf(d1) * np.sqrt(T)
        if vega < 1e-10:
            break
        sigma -= (price - market_price) / vega
        sigma = max(sigma, 0.001)
        if abs(price - market_price) < tol:
            break
    return sigma

voucher_strikes = {
    "VEV_4000": 4000, "VEV_4500": 4500, "VEV_5000": 5000,
    "VEV_5100": 5100, "VEV_5200": 5200, "VEV_5300": 5300,
    "VEV_5400": 5400, "VEV_5500": 5500, "VEV_6000": 6000,
    "VEV_6500": 6500,
}

# TTE: competition runs for 1M timestamps in a "year", and there are 6 rounds
# From prior rounds: T = 4/252 (about 4 days to expiry) — let's compute from data
# Actually the VEV vouchers are options on VELVETFRUIT_EXTRACT
# Let's compute IV per timestamp and see

print("\n  Average voucher mid prices and implied vol (per day, first 10%):")
print(f"  {'Strike':>8s}  {'Day':>3s}  {'MktMid':>8s}  {'VF_mid':>8s}  {'Intrinsic':>9s}  {'TimeVal':>8s}  {'IV':>6s}")

for day in range(3):
    vf_day = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day) &
                    (prices['timestamp'] <= BACKTEST_MAX)].set_index('timestamp')['mid_price']

    for vev, K in sorted(voucher_strikes.items(), key=lambda x: x[1]):
        vouch = prices[(prices['product'] == vev) & (prices['day'] == day) &
                       (prices['timestamp'] <= BACKTEST_MAX)].set_index('timestamp')

        if len(vouch) == 0:
            continue

        # Merge on timestamp
        merged = vouch[['mid_price']].join(vf_day.rename('vf_mid'), how='inner')
        if len(merged) == 0:
            continue

        avg_mkt = merged['mid_price'].mean()
        avg_vf = merged['vf_mid'].mean()
        intrinsic = max(avg_vf - K, 0)
        time_val = avg_mkt - intrinsic

        # Compute avg IV
        # Assume T ≈ 5/252 (time to expiry within this round)
        # Actually TTE depends on remaining time: with 1M ts total, at ts 50k we have (1M-50k)/1M of round left
        # But the option expires at end of round 3, day 2
        # Let's try multiple TTE assumptions
        T_guess = 5 / 252  # ~5 trading days

        # Sample IV at a few timestamps
        ivs = []
        for ts in merged.index[::max(1, len(merged)//50)]:
            S = merged.loc[ts, 'vf_mid']
            mkt = merged.loc[ts, 'mid_price']
            if mkt > max(S - K, 0) + 0.01:
                iv = implied_vol(mkt, S, K, T_guess)
                if 0.01 < iv < 5.0:
                    ivs.append(iv)

        avg_iv = np.mean(ivs) if ivs else float('nan')

        print(f"  {vev:>8s}  {day:>3d}  {avg_mkt:>8.2f}  {avg_vf:>8.2f}  {intrinsic:>9.2f}  {time_val:>8.2f}  {avg_iv:>6.3f}" if not np.isnan(avg_iv) else
              f"  {vev:>8s}  {day:>3d}  {avg_mkt:>8.2f}  {avg_vf:>8.2f}  {intrinsic:>9.2f}  {time_val:>8.2f}  {'N/A':>6s}")

# Mispricing analysis: for each tick, compute BS price vs market price
print("\n\n  MISPRICING ANALYSIS (market mid - BS fair, avg over first 10%):")
print(f"  {'Strike':>8s}  {'Day':>3s}  {'Avg Edge':>9s}  {'Std Edge':>9s}  {'Edge/Std':>9s}  {'Pct Cheap':>9s}  {'Pct Exp':>9s}")

for day in range(3):
    vf_day = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day) &
                    (prices['timestamp'] <= BACKTEST_MAX)].set_index('timestamp')['mid_price']

    # First compute a single IV to use as "fair vol" — use ATM options
    # Use VEV_5200 or VEV_5300 as ATM proxy
    atm_ivs = []
    for atm_name in ['VEV_5200', 'VEV_5300']:
        K_atm = voucher_strikes[atm_name]
        vouch_atm = prices[(prices['product'] == atm_name) & (prices['day'] == day) &
                           (prices['timestamp'] <= BACKTEST_MAX)].set_index('timestamp')
        merged_atm = vouch_atm[['mid_price']].join(vf_day.rename('vf_mid'), how='inner')
        for ts in merged_atm.index[::max(1, len(merged_atm)//50)]:
            S = merged_atm.loc[ts, 'vf_mid']
            mkt = merged_atm.loc[ts, 'mid_price']
            if mkt > max(S - K_atm, 0) + 0.01:
                iv = implied_vol(mkt, S, K_atm, 5/252)
                if 0.01 < iv < 5.0:
                    atm_ivs.append(iv)

    fair_vol = np.mean(atm_ivs) if atm_ivs else 0.15
    print(f"\n  Day {day}: Using ATM fair vol = {fair_vol:.4f}")

    for vev, K in sorted(voucher_strikes.items(), key=lambda x: x[1]):
        vouch = prices[(prices['product'] == vev) & (prices['day'] == day) &
                       (prices['timestamp'] <= BACKTEST_MAX)].set_index('timestamp')
        merged = vouch[['mid_price']].join(vf_day.rename('vf_mid'), how='inner')
        if len(merged) == 0:
            continue

        edges = []
        for ts in merged.index[::max(1, len(merged)//100)]:
            S = merged.loc[ts, 'vf_mid']
            mkt = merged.loc[ts, 'mid_price']
            bs_fair = bs_call(S, K, 5/252, fair_vol)
            edges.append(mkt - bs_fair)

        edges = np.array(edges)
        avg_edge = edges.mean()
        std_edge = edges.std() if len(edges) > 1 else 0
        ratio = avg_edge / std_edge if std_edge > 0 else 0
        pct_cheap = 100 * (edges < 0).mean()  # market cheaper than fair
        pct_exp = 100 * (edges > 0).mean()    # market more expensive than fair

        print(f"  {vev:>8s}  {day:>3d}  {avg_edge:>9.2f}  {std_edge:>9.2f}  {ratio:>9.3f}  {pct_cheap:>8.1f}%  {pct_exp:>8.1f}%")


# ════════════════════════════════════════════════════════════════════════
# 6. TRADE DATA ANALYSIS
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("6. TRADE DATA ANALYSIS")
print("=" * 80)

print("\n  Trade counts and volumes by product/day:")
for prod in sorted(trades['symbol'].unique()):
    print(f"\n  {prod}:")
    for day in range(3):
        t = trades[(trades['symbol'] == prod) & (trades['day'] == day)]
        if len(t) == 0:
            continue
        early = t[t['timestamp'] <= BACKTEST_MAX]
        print(f"    Day {day}: {len(t)} trades, vol={t['quantity'].sum()}, "
              f"avg_price={t['price'].mean():.2f}, "
              f"early(0-99.9k): {len(early)} trades, vol={early['quantity'].sum()}")

print("\n  Bot (buyer/seller) activity:")
for prod in sorted(trades['symbol'].unique()):
    t = trades[trades['symbol'] == prod]
    buyers = t['buyer'].value_counts()
    sellers = t['seller'].value_counts()
    print(f"\n  {prod}:")
    print(f"    Top buyers:  {dict(buyers.head(5))}")
    print(f"    Top sellers: {dict(sellers.head(5))}")

# Are there specific bots that are consistently on one side?
print("\n  Buyer/Seller patterns for VF:")
vf_trades = trades[trades['symbol'] == 'VELVETFRUIT_EXTRACT']
if len(vf_trades) > 0:
    for entity in vf_trades['buyer'].dropna().unique():
        buys = vf_trades[vf_trades['buyer'] == entity]
        sells = vf_trades[vf_trades['seller'] == entity]
        if len(buys) > 0 or len(sells) > 0:
            print(f"    {entity}: bought {buys['quantity'].sum()} in {len(buys)} trades, "
                  f"sold {sells['quantity'].sum()} in {len(sells)} trades")
    for entity in vf_trades['seller'].dropna().unique():
        if entity not in vf_trades['buyer'].dropna().unique():
            buys = vf_trades[vf_trades['buyer'] == entity]
            sells = vf_trades[vf_trades['seller'] == entity]
            print(f"    {entity}: bought {buys['quantity'].sum()} in {len(buys)} trades, "
                  f"sold {sells['quantity'].sum()} in {len(sells)} trades")


# ════════════════════════════════════════════════════════════════════════
# 7. TIMESTAMP ANALYSIS — BIG MOVES & OPTIMAL TIMING
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("7. KEY TIMESTAMPS & OPTIMAL TIMING")
print("=" * 80)

for prod in ['VELVETFRUIT_EXTRACT', 'HYDROGEL_PACK']:
    print(f"\n  {prod} — Largest moves in first 10%:")
    for day in range(3):
        sub = prices[(prices['product'] == prod) & (prices['day'] == day) &
                     (prices['timestamp'] <= BACKTEST_MAX)].sort_values('timestamp')
        mid = sub.set_index('timestamp')['mid_price']
        moves = mid.diff().abs()
        top5 = moves.nlargest(5)
        print(f"    Day {day} top moves: {dict(top5.items())}")

# Optimal entry/exit for VF
print("\n  VELVETFRUIT OPTIMAL ENTRY/EXIT (first 10%):")
for day in range(3):
    vf = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day) &
                (prices['timestamp'] <= BACKTEST_MAX)].sort_values('timestamp')
    mid = vf.set_index('timestamp')['mid_price']

    # Cumulative return from start
    cum_ret = (mid - mid.iloc[0])

    # When does VF hit its minimum and maximum?
    min_ts = cum_ret.idxmin()
    max_ts = cum_ret.idxmax()
    print(f"    Day {day}: min at ts={min_ts} (val={mid.loc[min_ts]:.1f}), "
          f"max at ts={max_ts} (val={mid.loc[max_ts]:.1f}), "
          f"range={mid.max()-mid.min():.1f}")

# At what timestamps do spreads widen / tighten?
print("\n  SPREAD TIME PATTERNS (first 10%, 10k-tick windows):")
for prod in ['VELVETFRUIT_EXTRACT', 'HYDROGEL_PACK']:
    print(f"\n  {prod}:")
    for day in range(3):
        sub = prices[(prices['product'] == prod) & (prices['day'] == day) &
                     (prices['timestamp'] <= BACKTEST_MAX)].copy()
        sub['spread'] = sub['ask_price_1'] - sub['bid_price_1']
        for t0 in range(0, 100000, 20000):
            chunk = sub[(sub['timestamp'] >= t0) & (sub['timestamp'] < t0+20000)]
            if len(chunk) > 0:
                print(f"    Day {day} [{t0:>6d}-{t0+20000:>6d}): spread={chunk['spread'].mean():.2f}  "
                      f"vol={chunk['bid_volume_1'].mean():.1f}+{chunk['ask_volume_1'].mean():.1f}")


# ════════════════════════════════════════════════════════════════════════
# 8. VOUCHER TIME-VARYING ANALYSIS
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("8. VOUCHER TIME-VARYING IV AND EDGE")
print("=" * 80)

# How does IV change over the first 10% of the day?
print("\n  IV over time for VEV_5300 and VEV_5400 (Day 1 as example):")
for vev_name in ['VEV_5200', 'VEV_5300', 'VEV_5400', 'VEV_5500']:
    K = voucher_strikes[vev_name]
    day = 1
    vf_day = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day)].set_index('timestamp')['mid_price']
    vouch = prices[(prices['product'] == vev_name) & (prices['day'] == day)].set_index('timestamp')
    merged = vouch[['mid_price']].join(vf_day.rename('vf_mid'), how='inner')

    print(f"\n  {vev_name} (K={K}):")
    for t0 in range(0, 100000, 20000):
        chunk = merged[(merged.index >= t0) & (merged.index < t0 + 20000)]
        if len(chunk) < 5:
            continue
        ivs = []
        for ts in chunk.index[::max(1, len(chunk)//20)]:
            S = chunk.loc[ts, 'vf_mid']
            mkt = chunk.loc[ts, 'mid_price']
            if mkt > max(S - K, 0) + 0.01:
                iv = implied_vol(mkt, S, K, 5/252)
                if 0.01 < iv < 5.0:
                    ivs.append(iv)
        if ivs:
            print(f"    [{t0:>6d}-{t0+20000:>6d}): IV={np.mean(ivs):.4f}  "
                  f"avg_mkt={chunk['mid_price'].mean():.2f}  avg_vf={chunk['vf_mid'].mean():.2f}")


# ════════════════════════════════════════════════════════════════════════
# 9. VOUCHER-SPECIFIC: WHICH STRIKES TO TRADE?
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("9. WHICH VOUCHER STRIKES HAVE MOST EDGE?")
print("=" * 80)

print("\n  For each strike, computing: avg(market_mid - BS_fair) across all days and timestamps")
print(f"  {'Strike':>8s}  {'Avg Edge':>9s}  {'Abs Edge':>9s}  {'Consistency':>11s}  {'Spread':>7s}  {'Volume':>7s}")

for vev, K in sorted(voucher_strikes.items(), key=lambda x: x[1]):
    all_edges = []
    all_spreads = []
    all_vols = []

    for day in range(3):
        vf_day = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day) &
                        (prices['timestamp'] <= BACKTEST_MAX)].set_index('timestamp')['mid_price']

        # Compute ATM vol for this day
        atm_ivs_day = []
        for atm_name in ['VEV_5200', 'VEV_5300']:
            K_atm = voucher_strikes[atm_name]
            vouch_atm = prices[(prices['product'] == atm_name) & (prices['day'] == day) &
                               (prices['timestamp'] <= BACKTEST_MAX)].set_index('timestamp')
            m = vouch_atm[['mid_price']].join(vf_day.rename('vf_mid'), how='inner')
            for ts in m.index[::max(1, len(m)//30)]:
                S = m.loc[ts, 'vf_mid']
                mkt = m.loc[ts, 'mid_price']
                if mkt > max(S - K_atm, 0) + 0.01:
                    iv = implied_vol(mkt, S, K_atm, 5/252)
                    if 0.01 < iv < 5.0:
                        atm_ivs_day.append(iv)
        fair_vol = np.mean(atm_ivs_day) if atm_ivs_day else 0.15

        vouch = prices[(prices['product'] == vev) & (prices['day'] == day) &
                       (prices['timestamp'] <= BACKTEST_MAX)].set_index('timestamp')
        merged = vouch[['mid_price', 'spread', 'bid_volume_1', 'ask_volume_1']].join(vf_day.rename('vf_mid'), how='inner')

        for ts in merged.index[::max(1, len(merged)//50)]:
            S = merged.loc[ts, 'vf_mid']
            mkt = merged.loc[ts, 'mid_price']
            bs_fair = bs_call(S, K, 5/252, fair_vol)
            all_edges.append(mkt - bs_fair)

        all_spreads.extend(merged['spread'].dropna().tolist())
        all_vols.extend((merged['bid_volume_1'].fillna(0) + merged['ask_volume_1'].fillna(0)).tolist())

    if all_edges:
        edges = np.array(all_edges)
        avg_edge = edges.mean()
        abs_edge = np.abs(edges).mean()
        consistency = (edges > 0).mean() if avg_edge > 0 else (edges < 0).mean()
        avg_spread = np.mean(all_spreads) if all_spreads else 0
        avg_vol = np.mean(all_vols) if all_vols else 0
        print(f"  {vev:>8s}  {avg_edge:>9.2f}  {abs_edge:>9.2f}  {consistency:>10.1%}  {avg_spread:>7.2f}  {avg_vol:>7.1f}")


# ════════════════════════════════════════════════════════════════════════
# 10. VOL SMILE/SKEW
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("10. VOLATILITY SMILE / SKEW")
print("=" * 80)

for day in range(3):
    print(f"\n  Day {day} (first 10%, T=5/252):")
    vf_day = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day) &
                    (prices['timestamp'] <= BACKTEST_MAX)].set_index('timestamp')['mid_price']
    avg_vf = vf_day.mean()

    print(f"  Average VF spot = {avg_vf:.1f}")
    print(f"  {'Strike':>8s}  {'K/S':>6s}  {'MktMid':>8s}  {'IV':>7s}  {'Delta':>7s}")

    for vev, K in sorted(voucher_strikes.items(), key=lambda x: x[1]):
        vouch = prices[(prices['product'] == vev) & (prices['day'] == day) &
                       (prices['timestamp'] <= BACKTEST_MAX)].set_index('timestamp')
        merged = vouch[['mid_price']].join(vf_day.rename('vf_mid'), how='inner')
        if len(merged) == 0:
            continue

        avg_mkt = merged['mid_price'].mean()
        avg_S = merged['vf_mid'].mean()

        if avg_mkt > max(avg_S - K, 0) + 0.01:
            iv = implied_vol(avg_mkt, avg_S, K, 5/252)
            d1 = (np.log(avg_S / K) + 0.5 * iv**2 * 5/252) / (iv * np.sqrt(5/252))
            delta = norm.cdf(d1)
        else:
            iv = 0
            delta = 1.0 if avg_S > K else 0.0

        moneyness = K / avg_S
        print(f"  {vev:>8s}  {moneyness:>6.3f}  {avg_mkt:>8.2f}  {iv:>7.4f}  {delta:>7.3f}")


# ════════════════════════════════════════════════════════════════════════
# 11. SUMMARY & ACTIONABLE FINDINGS
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("11. SUMMARY & ACTIONABLE FINDINGS")
print("=" * 80)

# Hydrogel optimal fair
print("\n  HYDROGEL OPTIMAL FAIR VALUE:")
for day in range(3):
    hg = prices[(prices['product'] == 'HYDROGEL_PACK') & (prices['day'] == day) &
                (prices['timestamp'] <= BACKTEST_MAX)]
    print(f"    Day {day}: Use fair = {hg['mid_price'].mean():.0f} "
          f"(range {hg['mid_price'].min():.0f}-{hg['mid_price'].max():.0f})")

# VF trend
print("\n  VELVETFRUIT TREND:")
for day in range(3):
    vf = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day) &
                (prices['timestamp'] <= BACKTEST_MAX)].sort_values('timestamp')
    mid = vf['mid_price']
    ret = (mid.iloc[-1] - mid.iloc[0])
    print(f"    Day {day}: net move = {ret:+.1f} ({ret/mid.iloc[0]*100:+.3f}%)")

# Voucher edge
print("\n  VOUCHER EDGE RANKING (which to trade):")
print("    → See section 9 above for full breakdown")
print("    → Deep ITM (VEV_4000, VEV_4500): delta ~1, trade like VF, low vol edge")
print("    → ATM (VEV_5200, VEV_5300): most liquid, most time value, most IV edge")
print("    → OTM (VEV_6000, VEV_6500): low prices, wide spreads, thin volume")

# Timing
print("\n  TIMING RECOMMENDATIONS:")
for day in range(3):
    vf = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day) &
                (prices['timestamp'] <= BACKTEST_MAX)].sort_values('timestamp')
    mid = vf.set_index('timestamp')['mid_price']

    # Find when VF starts trending
    rolling_50 = mid.rolling(50).mean()
    first_cross = None
    for ts in rolling_50.dropna().index:
        if abs(mid.loc[ts] - rolling_50.loc[ts]) > 2:
            first_cross = ts
            break

    print(f"    Day {day}: VF trend detectable from ts~{first_cross}")

print("\n  COMPETITION WINDOW: timestamps 0-999,900 (full day)")
print("  BACKTEST WINDOW: timestamps 0-99,900 (first 10%)")
print("  → All analysis above focused on first 10% to match backtest")

print("\n" + "=" * 80)
print("ANALYSIS COMPLETE")
print("=" * 80)
