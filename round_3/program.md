# autoresearch — IMC Prosperity Round 3 Trading Strategy

Adapted from Karpathy's autoresearch framework for autonomous trading strategy optimization.

## Context

We are competing in the IMC Prosperity algorithmic trading competition, Round 3.
Three new tradable products: HYDROGEL_PACK, VELVETFRUIT_EXTRACT, and 10 call-option vouchers
(VEV_4000 through VEV_6500, strike prices are their names, expiry in ~5 days from day 0).

**Key facts from data analysis:**
- 1 full Solvenarian day = 1,000,000 timestamps. Competition window = ts 0–99,900 (10% of a day).
- VELVETFRUIT_EXTRACT (underlying): ranges 5198–5300, trending up over days 0–2.
- VEV_5300 market edge to short: ~$17 at start. VEV_5400: ~$11. VEV_5500: ~$5.7.
- After timestamp ~65K the underlying tends to spike upward → OTM call shorts lose money.
- FLATTEN_AFTER_TIMESTAMP = 60K is the safe cutoff (locks in profits before the spike).
- HYDROGEL_PACK is mean-reverting around 9970–9990 but caused losses when inventory > 50.

**Current baseline:** avg_pnl ≈ 3,520.33 across days 0–2 (from backtest.py).
**Last competition result:** 4,925 (up from original 1,645).

**New observation from competition chart:** There's a massive early dip (0–40K) to around -7,500
before recovering. This is likely VEV_5200 (near-ATM) and/or hydrogel building inventory while
the market moves against us. The peak was ~9,000 at timestamp 62K. Key focus areas:
- Reduce early losses from VEV_5200 (cap it, delay entry, or raise edge_floor slightly)
- Hydrogel limit=50 may still be too aggressive early on
- The 65K flatten is cutting off ~3,000 in unrealized PnL from the peak at 62K

## Setup

1. Propose a run tag based on today's date (e.g. `apr25`).
2. Create branch: `git checkout -b autoresearch/<tag>` from main.
3. Read both in-scope files:
   - `round_3/trader copy.py` — **the only file you edit**
   - `round_3/backtest.py` — fixed evaluation harness, **do NOT modify**
4. Create `round_3/results.tsv` with header only:
   ```
   commit\tpnl\tstatus\tdescription
   ```
5. Confirm setup, then start the experiment loop immediately.

## The metric

`avg_pnl` from `grep "^pnl:" round_3/run.log` — **higher is better**.
The baseline is **678.67**. Any experiment that beats this is a keep.

## In-scope file: `trader copy.py`

Everything in this file is fair game. Key knobs:

| Parameter | Current | Safe range | Notes |
|---|---|---|---|
| `FLATTEN_AFTER_TIMESTAMP` | 60_000 | 50K–70K | DO NOT go above 75K — causes crash |
| `VOUCHER_TRADE_CAP` | 300 | 200–300 | Max position limit is 300 |
| `ACTIVE_VOUCHERS` | 5300,5400,5500 | See notes | Adding 5200 is risky (near-ATM) |
| `OPTION_EDGE_FLOOR[5300]` | 3.0 | 1.5–5.0 | Lower = more aggressive fills |
| `OPTION_EDGE_FLOOR[5400]` | 2.0 | 1.0–4.0 | |
| `OPTION_EDGE_FLOOR[5500]` | 1.5 | 0.5–3.0 | |
| `VOL_A` | 0.23074744 | 0.18–0.26 | Lower = more edge to short; DON'T go above 0.28 |
| `VOL_B` | 0.00240147 | free | |
| `VOL_C` | 0.02791249 | free | |
| passive quote size | 25 | 10–50 | In trade_voucher min(N, ...) |
| hydrogel | disabled | limit ≤ 50 | Re-enable with VERY tight limits |

## Ideas to try (roughly in order of expected impact)

**Tier 1 — fix the early -7500 dip (highest priority):**
1. Add a per-symbol cap for VEV_5200: create `VEV_5200_CAP = 150` and cap it separately.
   Use `limit = self.VEV_5200_CAP if symbol == "VEV_5200" else self.VOUCHER_TRADE_CAP` in trade_voucher.
2. Raise VEV_5200 edge_floor back to 4 or 6 to reduce early aggressive fills.
3. Reduce HYDROGEL_LIMIT from 50 to 20 (the hydrogel was oscillating early).
4. Skip VEV_5200 trading for first 15K timestamps: `if timestamp < 15000 and symbol == "VEV_5200": continue`.
5. Try FLATTEN_AFTER_TIMESTAMP = 62K (competition peaked at 62K, 65K gave up gains on the way down).

**Tier 2 — squeeze more from existing strategy:**
6. Try different HYDROGEL_FAIR values: 9960, 9970 (current is 9980).
7. Tune hydrogel quote size from 3 to 5.
8. Try passive quote size 50 or 60 for vouchers.
9. Add VEV_5100 to ACTIVE_VOUCHERS with edge_floor=8 (similar to 5200 approach).
10. Try VOUCHER_TRADE_CAP = 250 with VEV_5200_CAP = 100 (more conservative on risky strike).

**Tier 3 — more speculative:**
11. Momentum-gated VEV_5200: only short if velvet_mid < previous_mid (store in traderData).
12. Adaptive hydrogel fair: track rolling mid via traderData, use as fair value.
13. Try VOL_A = 0.21, VOL_C = 0.025 combinations.
14. Try flattening VEV_5200 earlier (45K) but keeping 5300/5400/5500 until 65K.

**What NOT to try:**
- `FLATTEN_AFTER_TIMESTAMP` > 70K (competition confirmed crash after ~65K)
- `VOL_A` > 0.28 (eliminates all edge)
- HYDROGEL_LIMIT > 50 (caused -$3K in earlier run)
- Longing any option (pure directional bet)

## Output format

```
day_0_pnl: 1234.56
day_1_pnl:  890.12
day_2_pnl: 1100.34
avg_pnl:   1074.67
pnl: 1074.67
```

## Logging

`round_3/results.tsv` (do NOT commit this file — leave untracked):
```
commit  pnl     status  description
a1b2c3d 678.67  keep    baseline
b2c3d4e 820.00  keep    flatten at 62K instead of 60K
c3d4e5f 600.00  discard  vol_a 0.20 — worse on day1
```

Columns: git commit (7 chars), pnl (2dp), status (keep/discard/crash), description.

## The experiment loop

LOOP FOREVER:

1. Check git state: `git log --oneline -3` and `git status`.
2. Pick an experiment idea (work through the tier list; revisit if stuck).
3. Edit `round_3/trader copy.py`.
4. Commit: `git add "round_3/trader copy.py" && git commit -m "experiment: <description>"`.
5. Run backtest: `cd /Users/karina/Documents/IMC_PlanckHorizon/round_3 && python backtest.py > run.log 2>&1`.
6. Read result: `grep "^pnl:\|^day_" round_3/run.log`.
7. If grep empty or pnl=0: `tail -30 round_3/run.log` → fix obvious bugs, or log as crash+discard.
8. Log to `round_3/results.tsv`.
9. If pnl **improved** vs current best: keep commit, advance.
10. If pnl **not improved**: `git reset --hard HEAD~1`, revert.

**NEVER STOP** unless manually interrupted. No asking "should I continue?".
Aim for 20+ experiments. The backtest runs in seconds, so you can iterate fast.
If you run out of tier-1/2 ideas, combine them or try random perturbations of the best config.
