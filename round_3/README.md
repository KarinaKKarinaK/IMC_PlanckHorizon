# Round 3 - Solvenar Strategy

This folder contains the final Round 3 trader used for the Solvenar / GOAT options round.

## Files

- `trader.py` - final timed-flatten voucher strategy.

## Strategy Summary

The final strategy is intentionally narrow and based on the live submission logs:

- Trades only `VEV_5300` and `VEV_5400`.
- Does not trade `HYDROGEL_PACK` after live logs showed Hydrogel was the largest loss contributor.
- Does not delta hedge with `VELVETFRUIT_EXTRACT` after logs showed the hedge consumed the voucher edge.
- Caps active voucher exposure at `200` contracts per voucher.
- Starts flattening voucher positions at timestamp `60000` and stops trading after that.

Expected behavior from the local replay against submission `379982`:

- Previous actual run: about `+173.54` PnL.
- Timed-flatten replay estimate: about `+1820.0` PnL.
- Replay worst drawdown: about `-1175.0` PnL.
- Final replay position: flat.

## Local Artifacts Not Yet Uploaded

The full local artifact set is about 26 MB and is available locally under:

- `/Users/amina/Downloads/ROUND_3/prices_round_3_day_0.csv`
- `/Users/amina/Downloads/ROUND_3/prices_round_3_day_1.csv`
- `/Users/amina/Downloads/ROUND_3/prices_round_3_day_2.csv`
- `/Users/amina/Downloads/ROUND_3/trades_round_3_day_0.csv`
- `/Users/amina/Downloads/ROUND_3/trades_round_3_day_1.csv`
- `/Users/amina/Downloads/ROUND_3/trades_round_3_day_2.csv`
- `/Users/amina/Downloads/378939/*.json`
- `/Users/amina/Downloads/378939/*.log`
- `/Users/amina/Downloads/378939/*.py`

Recommended repo structure for those files:

```text
round_3/
  trader.py
  README.md
  data/
    prices_round_3_day_0.csv
    prices_round_3_day_1.csv
    prices_round_3_day_2.csv
    trades_round_3_day_0.csv
    trades_round_3_day_1.csv
    trades_round_3_day_2.csv
  submissions/
    378939.py
    378939.json
    378939.log
    379493.py
    379493.json
    379493.log
    379751.py
    379751.json
    379751.log
    379982.py
    379982.json
    379982.log
```

The local GitHub CLI token was invalid during upload, so the large CSV/log artifacts were not pushed by `git push`. Re-authenticate with `gh auth login` locally, then copy the artifacts into the structure above and commit them.
