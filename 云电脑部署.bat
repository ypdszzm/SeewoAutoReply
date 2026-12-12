@echo off
chcp 936 >nul
setlocal EnableExtensions
title 云电脑部署

set "SRC=%~dp0"
set "TARGET=D:\SeewoAutoReply"
if not exist D:\ set "TARGET=C:\SeewoAutoReply"

echo ============================================================
echo   部署到 %TARGET%
echo ============================================================
echo.

if not exist "%TARGET%" mkdir "%TARGET%"

echo [1/4] 复制文件 ...
for %%F in (SeewoAutoReply.exe SeewoConfig.exe SeewoStudentSender.exe config.json Setsuna-Chinese.md deploy.bat stop.bat 强关.bat 更新cookie.bat 学生端发消息.bat 学生端监听.bat ffmpeg.exe 添加账号.bat 说明.txt) do (
    if exist "%SRC%%%F" copy /y "%SRC%%%F" "%TARGET%\" >nul
)

cd /d "%TARGET%"

echo [2/4] 写入开机自启 ...
SeewoAutoReply.exe --install-autostart

echo [3/4] 启动（看门狗模式）...
start "" "%TARGET%\SeewoAutoReply.exe" --watchdog

echo [4/4] 等 5 秒，看日志 ...
timeout /t 5 /nobreak >nul
powershell -NoProfile -Command "if (Test-Path run.log) { Get-Content -Encoding UTF8 run.log -Tail 12 } else { 'run.log 还没生成，稍等一下再手动看' }"

echo.
echo ============================================================
echo   完成。看上面的日志：
echo     出现 首次拉取 / 正在运行  = 成功
echo     出现 40105 / 40106        = cookie 失效，重新配置
echo   确认没问题后可以关闭远程桌面（不要点"注销"）
echo ============================================================
echo.
pause
exit /b 0