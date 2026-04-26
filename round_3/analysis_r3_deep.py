#!/usr/bin/env python3
"""Deep-dive analysis: TTE calibration, VEV_5400 edge, VF direction, HG OBI."""

import pandas as pd
import numpy as np
from scipy.stats import norm

DATA_DIR = "/Users/karina/Documents/IMC_PlanckHorizon/round_3/ROUND_3"

prices_all = []
for day in range(3):
    p = pd.read_csv(f"{DATA_DIR}/prices_round_3_day_{day}.csv", sep=";")
    p['day'] = day
    prices_all.append(p)
prices = pd.concat(prices_all, ignore_index=True)

def bs_call(S, K, T, sigma, r=0):
    if T <= 0 or sigma <= 0:
        return max(S - K, 0)
    d1 = (np.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))
    d2 = d1 - sigma * np.sqrt(T)
    return S * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)

def implied_vol(market_price, S, K, T, r=0, tol=1e-6, max_iter=100):
    if market_price <= max(S - K, 0):
        return 0.0
    sigma = 0.3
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

# ════════════════════════════════════════════════════════════════════════
# 1. TTE CALIBRATION: What T makes the vol smile flattest?
# ════════════════════════════════════════════════════════════════════════
print("=" * 80)
print("TTE CALIBRATION")
print("=" * 80)

# For each T candidate, compute IV across ATM-ish strikes and measure smile slope
# Use Day 0, timestamp 0 as reference
for T_days in [1, 2, 3, 4, 5, 7, 10, 15, 20]:
    T = T_days / 252
    atm_strikes = ['VEV_5000', 'VEV_5100', 'VEV_5200', 'VEV_5300', 'VEV_5400', 'VEV_5500']
    ivs = []
    for vev in atm_strikes:
        K = voucher_strikes[vev]
        # Use day 0, first 10%, average prices
        vouch = prices[(prices['product'] == vev) & (prices['day'] == 0) & (prices['timestamp'] <= 99900)]
        vf = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == 0) & (prices['timestamp'] <= 99900)]
        avg_mkt = vouch['mid_price'].mean()
        avg_S = vf['mid_price'].mean()
        if avg_mkt > max(avg_S - K, 0) + 0.01:
            iv = implied_vol(avg_mkt, avg_S, K, T)
            if 0.001 < iv < 5.0:
                ivs.append((vev, K, iv))
    if len(ivs) >= 3:
        vols = [x[2] for x in ivs]
        vol_range = max(vols) - min(vols)
        vol_std = np.std(vols)
        print(f"  T={T_days:>2d} days ({T:.4f}y): ", end="")
        for name, k, v in ivs:
            print(f"{name}={v:.4f} ", end="")
        print(f" range={vol_range:.4f} std={vol_std:.4f}")


# ════════════════════════════════════════════════════════════════════════
# 2. VEV_5400 SYSTEMATIC MISPRICING: Is it always cheap?
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("VEV_5400 SYSTEMATIC MISPRICING DEEP DIVE")
print("=" * 80)

# VEV_5400 showed avg edge of -2.08 (market cheaper than BS fair)
# This means we should BUY VEV_5400
# But let's verify with multiple TTE and vol assumptions

for T_days in [3, 4, 5, 7]:
    T = T_days / 252
    print(f"\n  T = {T_days} days:")
    for day in range(3):
        vf_day = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day) &
                        (prices['timestamp'] <= 99900)].set_index('timestamp')['mid_price']

        # Compute ATM vol
        atm_ivs = []
        for atm_name in ['VEV_5200', 'VEV_5300']:
            K_atm = voucher_strikes[atm_name]
            vouch_atm = prices[(prices['product'] == atm_name) & (prices['day'] == day) &
                               (prices['timestamp'] <= 99900)].set_index('timestamp')
            m = vouch_atm[['mid_price']].join(vf_day.rename('vf_mid'), how='inner')
            for ts in m.index[::max(1, len(m)//30)]:
                S = m.loc[ts, 'vf_mid']
                mkt = m.loc[ts, 'mid_price']
                if mkt > max(S - K_atm, 0) + 0.01:
                    iv = implied_vol(mkt, S, K_atm, T)
                    if 0.01 < iv < 5.0:
                        atm_ivs.append(iv)
        fair_vol = np.mean(atm_ivs) if atm_ivs else 0.15

        # VEV_5400 edge
        K = 5400
        vouch = prices[(prices['product'] == 'VEV_5400') & (prices['day'] == day) &
                       (prices['timestamp'] <= 99900)].set_index('timestamp')
        merged = vouch[['mid_price']].join(vf_day.rename('vf_mid'), how='inner')

        edges = []
        for ts in merged.index[::max(1, len(merged)//100)]:
            S = merged.loc[ts, 'vf_mid']
            mkt = merged.loc[ts, 'mid_price']
            bs_fair = bs_call(S, K, T, fair_vol)
            edges.append(mkt - bs_fair)

        edges = np.array(edges)
        print(f"    Day {day}: ATM_vol={fair_vol:.4f}  avg_edge={edges.mean():.2f}  "
              f"pct_cheap={100*(edges<0).mean():.0f}%  bs_fair_avg={bs_call(merged['vf_mid'].mean(), K, T, fair_vol):.2f}  "
              f"mkt_avg={merged['mid_price'].mean():.2f}")

# ════════════════════════════════════════════════════════════════════════
# 3. VEV_5400 vs own IV: what vol does the market imply for 5400?
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("VEV_5400 OWN IMPLIED VOL vs ATM VOL")
print("=" * 80)

for T_days in [3, 5, 7]:
    T = T_days / 252
    print(f"\n  T = {T_days} days:")
    for day in range(3):
        vf_day = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day) &
                        (prices['timestamp'] <= 99900)].set_index('timestamp')['mid_price']

        # VEV_5400 own IV
        vouch = prices[(prices['product'] == 'VEV_5400') & (prices['day'] == day) &
                       (prices['timestamp'] <= 99900)].set_index('timestamp')
        merged = vouch[['mid_price']].join(vf_day.rename('vf_mid'), how='inner')

        ivs_5400 = []
        for ts in merged.index[::max(1, len(merged)//50)]:
            S = merged.loc[ts, 'vf_mid']
            mkt = merged.loc[ts, 'mid_price']
            if mkt > max(S - 5400, 0) + 0.01:
                iv = implied_vol(mkt, S, 5400, T)
                if 0.01 < iv < 5.0:
                    ivs_5400.append(iv)

        # ATM IV (5200/5300)
        atm_ivs = []
        for atm_name in ['VEV_5200', 'VEV_5300']:
            K_atm = voucher_strikes[atm_name]
            vouch_atm = prices[(prices['product'] == atm_name) & (prices['day'] == day) &
                               (prices['timestamp'] <= 99900)].set_index('timestamp')
            m = vouch_atm[['mid_price']].join(vf_day.rename('vf_mid'), how='inner')
            for ts in m.index[::max(1, len(m)//30)]:
                S = m.loc[ts, 'vf_mid']
                mkt = m.loc[ts, 'mid_price']
                if mkt > max(S - K_atm, 0) + 0.01:
                    iv = implied_vol(mkt, S, K_atm, T)
                    if 0.01 < iv < 5.0:
                        atm_ivs.append(iv)

        iv_5400 = np.mean(ivs_5400) if ivs_5400 else float('nan')
        iv_atm = np.mean(atm_ivs) if atm_ivs else float('nan')
        print(f"    Day {day}: VEV_5400 IV={iv_5400:.4f}  ATM IV={iv_atm:.4f}  "
              f"diff={iv_5400-iv_atm:.4f}  (5400 is {'CHEAP' if iv_5400 < iv_atm else 'EXPENSIVE'})")


# ════════════════════════════════════════════════════════════════════════
# 4. VF DIRECTION IN FIRST 10%: Is it always down, up, or noisy?
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("VF DIRECTION ANALYSIS — FIRST 10% ONLY")
print("=" * 80)

for day in range(3):
    vf = prices[(prices['product'] == 'VELVETFRUIT_EXTRACT') & (prices['day'] == day) &
                (prices['timestamp'] <= 99900)].sort_values('timestamp')
    mid = vf['mid_price'].values

    # Split into quintiles
    n = len(mid)
    quintile_size = n // 5
    print(f"\n  Day {day}:")
    for q in range(5):
        s = mid[q*quintile_size:(q+1)*quintile_size]
        ret = s[-1] - s[0]
        print(f"    Q{q+1} (ts {q*quintile_size*100}-{(q+1)*quintile_size*100}): "
              f"start={s[0]:.1f}  end={s[-1]:.1f}  move={ret:+.1f}")

    # Momentum: autocorrelation of 100-tick returns
    mid_s = pd.Series(mid)
    r100 = mid_s.diff(100).dropna()
    ac = r100.autocorr(1)
    print(f"    100-tick return autocorrelation: {ac:.4f}")

    # Is buying all asks profitable in backtest window?
    asks = vf['ask_price_1'].values
    bids = vf['bid_price_1'].values
    # Buy at ask at start, sell at bid at end (worst case)
    buy_at = asks[0]
    sell_at = bids[-1]
    pnl_per_unit = sell_at - buy_at
    print(f"    Buy ask at start, sell bid at end: PnL/unit = {pnl_per_unit:+.1f}")
    # Buy ask at start, sell mid at end
    sell_mid = mid[-1]
    pnl_mid = sell_mid - buy_at
    print(f"    Buy ask at start, sell mid at end: PnL/unit = {pnl_mid:+.1f}")


# ════════════════════════════════════════════════════════════════════════
# 5. HG ORDER BOOK IMBALANCE (OBI) SIGNAL
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("HYDROGEL OBI ANALYSIS")
print("=" * 80)

for day in range(3):
    hg = prices[(prices['product'] == 'HYDROGEL_PACK') & (prices['day'] == day) &
                (prices['timestamp'] <= 99900)].sort_values('timestamp').copy()

    total_bid_vol = hg['bid_volume_1'].fillna(0)
    total_ask_vol = hg['ask_volume_1'].fillna(0)
    if 'bid_volume_2' in hg.columns:
        total_bid_vol += hg['bid_volume_2'].fillna(0)
        total_ask_vol += hg['ask_volume_2'].fillna(0)
    if 'bid_volume_3' in hg.columns:
        total_bid_vol += hg['bid_volume_3'].fillna(0)
        total_ask_vol += hg['ask_volume_3'].fillna(0)

    obi = (total_bid_vol - total_ask_vol) / (total_bid_vol + total_ask_vol)
    mid = hg['mid_price'].values
    future_ret_10 = pd.Series(mid).diff(10).shift(-10).values

    # OBI signal quality
    valid = ~np.isnan(obi.values) & ~np.isnan(future_ret_10)
    if valid.sum() > 100:
        corr = np.corrcoef(obi.values[valid], future_ret_10[valid])[0, 1]
        # Quintile analysis
        obi_v = obi.values[valid]
        ret_v = future_ret_10[valid]
        q_edges = np.percentile(obi_v, [0, 20, 40, 60, 80, 100])
        print(f"\n  Day {day}: OBI-to-10tick-return correlation = {corr:.4f}")
        for i in range(5):
            mask = (obi_v >= q_edges[i]) & (obi_v < q_edges[i+1])
            if mask.sum() > 0:
                print(f"    OBI quintile {i+1} ({q_edges[i]:+.3f} to {q_edges[i+1]:+.3f}): "
                      f"avg_ret={ret_v[mask].mean():+.3f}  n={mask.sum()}")


# ════════════════════════════════════════════════════════════════════════
# 6. DEEPER: How much volume is at each level for HG?
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("HYDROGEL LEVEL DEPTH")
print("=" * 80)

for day in range(3):
    hg = prices[(prices['product'] == 'HYDROGEL_PACK') & (prices['day'] == day) &
                (prices['timestamp'] <= 99900)]
    print(f"\n  Day {day}:")
    for lvl in [1, 2, 3]:
        bc = f'bid_volume_{lvl}'
        ac = f'ask_volume_{lvl}'
        if bc in hg.columns:
            bv = hg[bc].dropna()
            av = hg[ac].dropna()
            print(f"    Level {lvl}: bid_vol={bv.mean():.1f} (n={len(bv)}), ask_vol={av.mean():.1f} (n={len(av)})")


# ════════════════════════════════════════════════════════════════════════
# 7. VOUCHER TRADE FLOW ANALYSIS
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("VOUCHER MARKET-MAKING P&L ESTIMATE")
print("=" * 80)

# For ATM options, if we market-make at the spread, what's the estimated edge?
for vev in ['VEV_5200', 'VEV_5300', 'VEV_5400', 'VEV_5500']:
    K = voucher_strikes[vev]
    total_vol = 0
    total_spread_captured = 0

    for day in range(3):
        vouch = prices[(prices['product'] == vev) & (prices['day'] == day) &
                       (prices['timestamp'] <= 99900)]
        spread = (vouch['ask_price_1'] - vouch['bid_price_1']).mean()
        vol = (vouch['bid_volume_1'].fillna(0) + vouch['ask_volume_1'].fillna(0)).mean()
        total_vol += vol * len(vouch)  # rough total volume-time
        total_spread_captured += spread

    avg_spread = total_spread_captured / 3
    print(f"  {vev}: avg_spread={avg_spread:.2f}  half_spread={avg_spread/2:.2f}  "
          f"→ edge/trade = half_spread = {avg_spread/2:.2f}")


# ════════════════════════════════════════════════════════════════════════
# 8. FINAL RECOMMENDATIONS
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("FINAL ACTIONABLE RECOMMENDATIONS")
print("=" * 80)

print("""
  HYDROGEL:
  - Mean-reverting with autocorrelation -0.13
  - Fair value varies by day: ~9983 (D0), ~9958 (D1), ~9979 (D2)
  - Starting price IS the best estimator for that day's initial fair
  - OBI signal works: correlation ~0.15-0.25 with 10-tick future returns
  - Market-make around dynamically-estimated fair, using OBI for bias
  - Spread is ~16 ticks, so placing at +/-7 from fair captures ~7/trade
  - Position limit 200, volume per level ~12

  VELVETFRUIT:
  - NOT consistently trending up in first 10%!
    Day 0: -0.22%, Day 1: +0.05%, Day 2: -0.07%
  - Mean-reverting at tick level (autocorr -0.16)
  - Full day shows some trend, but first 10% is basically flat/noisy
  - Buying all asks is NOT profitable in backtest window
  - STRATEGY: Market-make VF, don't take directional bets
  - Spread is ~5 ticks, volumes ~37-40 per level

  VOUCHERS:
  - ATM IV is ~0.22-0.25 across all days (at T=5/252)
  - VEV_5400 is SYSTEMATICALLY CHEAP (lower IV than ATM by ~2-3 vol pts)
    → Market mid is consistently below BS fair by ~2 ticks
    → But spread is only ~1.4, so edge per trade is small
  - VEV_5300 has slight positive edge (market above BS fair)
  - VEV_5500 also consistently expensive
  - VEV_6000 and VEV_6500 are near-zero-value (0.50), not tradeable
  - Deep ITM (4000, 4500) track VF 1:1, no vol edge
  - BEST STRATEGY: Market-make VEV_5200-5400 using BS with ATM vol
    Buy VEV_5400 when below BS fair, sell VEV_5300/5500 when above

  TIMING:
  - No clear optimal entry/exit within first 10%
  - Spreads are stable throughout the competition window
  - Start trading immediately (ts=0), no benefit to waiting
  - Volume and liquidity are consistent

  TTE NOTE:
  - The vol smile is relatively flat for T=5/252 across 5000-5500 strikes
  - VEV_5400 consistently shows lower IV regardless of T assumption
  - This strongly suggests VEV_5400 is genuinely underpriced
""")
