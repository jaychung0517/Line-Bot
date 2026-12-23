#!/bin/bash
# 用法：V1R_DATA=資料夾 ./run_checks.sh 交接檔.md 輸出資料夾
cd "$(dirname "$0")"; O=$2; mkdir -p "$O"
python3 check_signals.py "$1" > $O/signals.txt 2>&1 &
python3 check_main_table.py > $O/main_table.txt 2>&1 &
python3 check_periods_slippage.py > $O/periods_slippage.txt 2>&1 &
python3 check_segments.py > $O/segments.txt 2>&1 &
wait
python3 check_placebo.py a > $O/placebo_a.txt 2>&1 &
python3 check_placebo.py b > $O/placebo_b.txt 2>&1 &
python3 check_bootstrap.py > $O/bootstrap.txt 2>&1 &
wait
python3 check_walkforward.py > $O/walkforward.txt 2>&1 &
python3 check_wf_2008.py > $O/wf_2008.txt 2>&1 &
python3 check_intl.py > $O/intl.txt 2>&1 &
python3 check_1990s.py > $O/y1990s.txt 2>&1 &
wait
grep -l Traceback $O/*.txt
