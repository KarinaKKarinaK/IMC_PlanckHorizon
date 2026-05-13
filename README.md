# autoresearch · imc prosperity

An autonomous research agent — adapted from
[Andrej Karpathy's `autoresearch`](https://github.com/karpathy/autoresearch)
— left running overnight on the IMC Prosperity algorithmic-trading
competition. The agent edits one Python file, runs a fixed-budget
simulation, reads the result, and decides whether the change was worth
keeping. No human in the loop.

This repo contains the final highest-scoring strategy the agent produced
for each round, plus a static demo of the framework.

## Results

| Round | Universe                          | Baseline    | Final       | Δ      |
| ----- | --------------------------------- | ----------- | ----------- | ------ |
| 01    | IPR + ACO                         | 3,515       | 9,696       | 2.76×  |
| 03    | VEV vouchers (5300 / 5400 / 5500) | 1,645       | 4,925       | 2.99×  |
| 04    | VF MM + hydrogel · regime-adaptive | 26,576     | 43,202      | 1.63×  |
| 05    | 50-product universe · 25 pairs    | 1,037,270   | 1,653,770   | 1.59×  |

## Repo structure

```
round1/round1_trader.py    final · IPR trend follower + ACO best-quote MM
round3/round3_trader.py    final · VEV voucher shorting + timed flatten @ 60k
round4/round4_trader.py    final · VF MM + regime-adaptive hydrogel + voucher edge
round5/round5_trader.py    final · 25-pair statistical arbitrage portfolio

showcase/index.html        static demo of the framework (Vercel root)
vercel.json                deploy config — points Vercel at showcase/
```

Per-round market data lives in `roundN/data/` and is gitignored.

## Demo

The `showcase/` site visualises the autoresearch framework and each
round's algorithm, PnL curve, and baseline → final comparison.

```bash
# preview locally
open showcase/index.html
```

### Deploy to Vercel

The repo is already configured. Either:

- **Dashboard** — import the repo at [vercel.com/new](https://vercel.com/new).
  No build step is needed; `vercel.json` points the deploy at `showcase/`.
- **CLI** — `npm i -g vercel && vercel`.

## License

MIT
