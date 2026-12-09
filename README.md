# autoresearch: IMC Prosperity

An autonomous research agent, adapted from [Andrej Karpathy's `autoresearch`](https://github.com/karpathy/autoresearch), left running overnight on the IMC Prosperity algorithmic trading competition.

[Live demo](https://imc-planck-horizon.vercel.app) | [Details](docs/DETAILS.md)

![Framework architecture from the live demo](docs/screenshot.png)

## What it does

- Edits one Python file (the trading strategy), runs a fixed-budget simulation, reads the result, and decides whether to keep the change.
- Runs with no human in the loop.
- This repo holds the final highest-scoring strategy the agent produced for each round, plus a static demo of the framework.

## How it works

- `program.md`: human-written agent instructions, scoring rules and in-scope files.
- Agent: an LLM in a loop that proposes and applies code edits, runs the harness, and decides keep or discard.
- `trader.py`: the strategy. The only file the agent edits.
- `backtest.py`: fixed evaluation harness, never modified.
- `results.tsv`: append-only experiment log (commit, PnL, status, description).

## Recognition

IMC Prosperity 4: top 0.4% of 18,000+ teams.

## Results

| Round | Universe                           | Baseline  | Final     | Change |
| ----- | ---------------------------------- | --------- | --------- | ------ |
| 01    | IPR + ACO                          | 3,515     | 9,696     | 2.76x  |
| 03    | VEV vouchers (5300 / 5400 / 5500)  | 1,645     | 4,925     | 2.99x  |
| 04    | VF MM + hydrogel, regime-adaptive  | 26,576    | 43,202    | 1.63x  |
| 05    | 50-product universe, 25 pairs      | 1,037,270 | 1,653,770 | 1.59x  |

## Strategies

- Round 1: IPR trend follower + ACO best-quote market maker.
- Round 3: VEV voucher shorting with a timed flatten at 60k.
- Round 4: VF market making, regime-adaptive hydrogel, voucher edge.
- Round 5: 25-pair statistical arbitrage portfolio.

## Tech stack

Python (strategies), static HTML/JS showcase deployed on Vercel.

## Run it locally

```bash
git clone https://github.com/KarinaKKarinaK/IMC_PlanckHorizon.git
cd IMC_PlanckHorizon
open showcase/index.html
```

Per-round market data lives in `roundN/data/` and is gitignored.

## More

- Repo structure, local preview and deploy steps: [docs/DETAILS.md](docs/DETAILS.md)

## License

MIT
