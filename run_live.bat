@echo off
chcp 65001 >nul
cd /d "%~dp0butian2"

rem 每一步都往 live_run.log 写 [STEP] 和退出码。
rem 为什么要写：sync_raw 要跑四分钟，中途被关机或任务计划掐掉时，
rem 日志里只剩半截进度条，界面无法判断"是没开始还是断了"。
rem 有 [STEP] 就能定位断点，界面也能明确告诉人今天没出单。
set PY=python
where python >nul 2>&1
if errorlevel 1 set PY=py

echo ===== %date% %time% ===== >> live_run.log

echo [STEP] sync_raw 补日线 >> live_run.log
%PY% sync_raw.py >> live_run.log 2>&1
echo [STEP] sync_raw 结束 code=%ERRORLEVEL% >> live_run.log

rem 行情快照单独一步。以前它靠手跑 fetch_spot.py，忘了跑界面就一直挂着
rem 上一周的涨停家数和现价——名单是今天的，快照是上周的，这种错位没人看得出来。
echo [STEP] fetch_spot 全市场快照 >> live_run.log
%PY% ..\fetch_spot.py >> live_run.log 2>&1
echo [STEP] fetch_spot 结束 code=%ERRORLEVEL% >> live_run.log

echo [STEP] ml_daily 全市场打分 >> live_run.log
%PY% ml_daily.py >> live_run.log 2>&1
echo [STEP] ml_daily 结束 code=%ERRORLEVEL% >> live_run.log

echo [STEP] quality_gate 基本面体检 >> live_run.log
%PY% quality_gate.py >> live_run.log 2>&1
echo [STEP] quality_gate 结束 code=%ERRORLEVEL% >> live_run.log

echo [STEP] v20_pick 生成买入计划 >> live_run.log
%PY% v20_pick.py >> live_run.log 2>&1
echo [STEP] v20_pick 结束 code=%ERRORLEVEL% >> live_run.log

echo [DONE] %date% %time% >> live_run.log
