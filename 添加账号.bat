@echo off
chcp 936 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title 添加账号

echo ============================================================
echo   在这台机器上再加一个账号（配置、存档、日志全部独立）
echo ============================================================
echo.
echo   名字用字母、数字或中文，例如：同学B
echo   每个账号有自己的 cookie / API Key / 存档
echo.
set /p NAME=请输入账号名: 
if "%NAME%"=="" (
    echo.
    echo 没输入名字，退出。
    pause
    exit /b 1
)

echo.
echo [1/2] 打开配置向导（账号: %NAME%）...
echo       请填他自己的：cookie、4 个 uid、DeepSeek Key
echo.
start /wait "" "SeewoConfig.exe" --profile "%NAME%"

echo.
echo [2/2] 配置窗口已关闭，开始启动这个账号 ...
echo.
call deploy.bat "%NAME%"