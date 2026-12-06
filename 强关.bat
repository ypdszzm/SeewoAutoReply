@echo off
chcp 936 >nul
title 强制停止（兜底用）
cd /d "%~dp0"

echo ============================================
echo   强制结束所有 SeewoAutoReply / SeewoStudentSender
echo   （正常情况请优先用 stop.bat）
echo ============================================
echo.

echo [1/3] 先按 pid 正常停一次 ...
SeewoAutoReply.exe --stop >nul 2>&1
chcp 936 >nul
echo.

echo [2/3] 清理残留进程 ...
taskkill /F /IM SeewoAutoReply.exe >nul 2>&1
taskkill /F /IM SeewoStudentSender.exe >nul 2>&1
chcp 936 >nul
echo 已清理。
echo.

echo [3/3] 删除 pid 文件 ...
del /q worker.pid 2>nul
del /q watchdog.pid 2>nul
echo 完成。
echo.
echo 当前残留：
tasklist /FI "IMAGENAME eq SeewoAutoReply.exe" | find /I "SeewoAutoReply.exe" >nul && echo   SeewoAutoReply.exe 还在跑！ || echo   无
echo.
pause
exit /b 0