import prosperity4bt.data as bt_data
bt_data.LIMITS["ASH_COATED_OSMIUM"] = 80
bt_data.LIMITS["INTARIAN_PEPPER_ROOT"] = 80

from prosperity4bt.runner import run_backtest
from prosperity4bt.file_reader import FileSystemReader
from prosperity4bt.models import TradeMatchingMode
from pathlib import Path
from trader import Trader

file_reader = FileSystemReader(Path("."))

total_pnl = 0
for day in [-2, -1, 0]:
    result = run_backtest(
        trader=Trader(),
        file_reader=file_reader,
        round_num=1,
        day_num=day,
        print_output=False,
        trade_matching_mode=TradeMatchingMode.worse,
        no_names=True,
        show_progress_bar=False,
    )

    # Extract PnL from activity logs - last column is PnL
    max_ts = max(log.timestamp for log in result.activity_logs)
    last_logs = [log for log in result.activity_logs if log.timestamp == max_ts]
    day_pnl = sum(log.columns[-1] for log in last_logs)
    print(f"Day {day}: PnL = {day_pnl:,.0f}")
    for log in last_logs:
        print(f"  {log}")
    total_pnl += day_pnl

print(f"\nTotal PnL across 3 days: {total_pnl:,.0f}")
