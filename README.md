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

## More

Repo structure, local preview and deploy steps: [docs/DETAILS.md](docs/DETAILS.md).

## License

MIT
