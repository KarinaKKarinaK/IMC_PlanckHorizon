# Details

## Repo structure

```
round1/round1_trader.py    final: IPR trend follower + ACO best-quote MM
round3/round3_trader.py    final: VEV voucher shorting + timed flatten at 60k
round4/round4_trader.py    final: VF MM + regime-adaptive hydrogel + voucher edge
round5/round5_trader.py    final: 25-pair statistical arbitrage portfolio

showcase/index.html        static demo of the framework (Vercel root)
vercel.json                deploy config, points Vercel at showcase/
```

Per-round market data lives in `roundN/data/` and is gitignored.

## Showcase site

The `showcase/` site visualises the autoresearch framework and each
round's algorithm, PnL curve, and baseline to final comparison.

```bash
# preview locally
open showcase/index.html
```

## Deploy to Vercel

The repo is already configured. Either:

- **Dashboard**: import the repo at [vercel.com/new](https://vercel.com/new).
  No build step is needed; `vercel.json` points the deploy at `showcase/`.
- **CLI**: `npm i -g vercel && vercel`.
