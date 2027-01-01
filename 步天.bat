@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 双击没反应，十次有九次是 pywebview 不在。
rem pythonw 没有控制台，导入失败会静默退出——看起来就像程序坏了。
rem 所以先自检，缺了就补装；装不上就明说，不要装死。
set PY=python
where python >nul 2>&1
if errorlevel 1 set PY=py

%PY% -c "import webview" >nul 2>&1
if errorlevel 1 (
    echo [butian] 缺少 pywebview，正在安装 ...
    %PY% -m pip install pywebview
    if errorlevel 1 (
        echo [butian] 安装失败。检查网络后重试，或手动 pip install pywebview
        pause
        exit /b 1
    )
)

start "" pythonw "butian\app.py" %*
