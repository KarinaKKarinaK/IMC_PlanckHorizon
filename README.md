# Planck Horizon: autoresearch for IMC Prosperity

An autonomous research agent that improved its own trading strategies overnight, with no human in the loop. Adapted from [Andrej Karpathy's `autoresearch`](https://github.com/karpathy/autoresearch) and run on the IMC Prosperity 4 algorithmic trading competition, where it placed in the top 0.4% of 18,000+ teams.

**[Live demo](https://imc-planck-horizon.vercel.app)** | [Results](#results) | [How it works](#how-it-works) | [Repo structure](#repo-structure)

[![Framework overview from the live demo](docs/screenshot.png)](https://imc-planck-horizon.vercel.app)

## What it does

- Edits one Python file (the trading strategy), runs a fixed-budget simulation, reads the score, and decides whether the change was worth keeping.
- Repeats this loop overnight, keeping only the edits that raise PnL.
- This repo holds the final, highest-scoring strategy the agent produced for each round, plus a static site that walks through the framework and every round.

## Results

Baseline is the starting strategy for the round; final is the best version the agent kept.

| Round | Universe                           | Baseline  | Final     | Change |
| ----- | ---------------------------------- | --------- | --------- | ------ |
| 01    | IPR + ACO                          | 3,515     | 9,696     | 2.76x  |
| 03    | VEV vouchers (5300 / 5400 / 5500)  | 1,645     | 4,925     | 2.99x  |
| 04    | VF MM + hydrogel, regime-adaptive  | 26,576    | 43,202    | 1.63x  |
| 05    | 50-product universe, 25 pairs      | 1,037,270 | 1,653,770 | 1.59x  |

## How it works

```mermaid
flowchart LR
    A[Agent proposes an edit to trader.py] --> B[Fixed-budget backtest]
    B --> C{PnL improved?}
    C -- yes --> D[Keep and log to results.tsv]
    C -- no --> E[Discard]
    D --> A
    E --> A
```

The framework has five parts (described on the live demo; only the final strategies are in this repo):

- `program.md`: human-written instructions, scoring rules and the files in scope.
- The agent: an LLM in a loop that proposes and applies code edits, runs the harness and decides keep or discard.
- `trader.py`: the strategy, and the only file the agent may edit.
- `backtest.py`: the fixed evaluation harness, never modified.
- `results.tsv`: an append-only log of every experiment (commit, PnL, status, description).

## Strategies the agent converged on

- **Round 1:** IPR trend follower plus an ACO best-quote market maker.
- **Round 3:** VEV voucher shorting with a timed flatten at 60k.
- **Round 4:** VF market making, regime-adaptive hydrogel and a voucher edge.
- **Round 5:** a 25-pair statistical arbitrage portfolio.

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

## Run the showcase locally

```bash
git clone https://github.com/KarinaKKarinaK/IMC_PlanckHorizon.git
cd IMC_PlanckHorizon
open showcase/index.html
```

No build step is needed. To deploy your own copy, import the repo at [vercel.com/new](https://vercel.com/new); `vercel.json` already points at `showcase/`.

## Tech stack

Python for the strategies; a static HTML and JavaScript showcase deployed on Vercel.
