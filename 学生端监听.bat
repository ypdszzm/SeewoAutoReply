@echo off
chcp 65001 >nul
title 学生端消息监听（Ctrl+C 退出）
cd /d "%~dp0"
if not exist "SeewoStudentSender.exe" (
    echo [错误] 同目录找不到 SeewoStudentSender.exe
    pause
    exit /b 1
)
SeewoStudentSender.exe --watch 5
echo.
pause