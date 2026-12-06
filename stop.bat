@echo off
chcp 936 >nul
cd /d "%~dp0"

set "PROFILE=%~1"
set "PROF_ARG="
if not "%PROFILE%"=="" set PROF_ARG=--profile "%PROFILE%"
if "%PROFILE%"=="" set PROFILE=default

echo 正在停止账号 %PROFILE% ...
SeewoAutoReply.exe %PROF_ARG% --stop
chcp 936 >nul
echo.
echo 停止其他账号可执行:  stop.bat 账号名
pause
exit /b 0
