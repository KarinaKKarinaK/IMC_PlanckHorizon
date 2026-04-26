#!/bin/bash
# Usage: ./run_exp.sh "description"
# Runs backtest, greps pnl, returns it
cd /Users/karina/Documents/IMC_PlanckHorizon/round_3
python backtest.py > run.log 2>&1
grep "^pnl:" run.log
