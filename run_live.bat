@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 这层壳只管两件事：找到 Python、双击能开。
rem 流水线的逻辑在 butian2\run_live.py 里——那里 Mac 和 Linux 也能跑。
rem 写死在 bat 里，等于每加一步都要改两遍，改完全世界只有 Windows 能用。
set PY=python
where python >nul 2>&1
if errorlevel 1 set PY=py

%PY% butian2\run_live.py %*
if errorlevel 1 pause
