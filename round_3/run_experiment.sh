#!/bin/bash
# Usage: run_experiment.sh <description>
cd /Users/karina/Documents/IMC_PlanckHorizon/round_3
python backtest.py > run.log 2>&1
PNL=$(grep "^pnl:" run.log | awk '{print $2}')
echo "$PNL"
