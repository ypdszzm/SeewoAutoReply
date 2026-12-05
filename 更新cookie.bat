@echo off
chcp 936 >nul
cd /d "%~dp0"
echo ============================================
echo   希沃云班自动回复 - 更新登录 cookie
echo ============================================
echo.
if not exist "SeewoAutoReply.exe" (
    echo [错误] 请把 cookie.txt 和本 bat 一起放到 SeewoAutoReply.exe 所在文件夹再运行。
    pause
    exit /b 1
)
if not exist "cookie.txt" (
    echo [错误] 同目录找不到 cookie.txt
    pause
    exit /b 1
)
set /p CK=<cookie.txt
if "%CK%"=="" (
    echo [错误] cookie.txt 是空的
    pause
    exit /b 1
)
echo 已读取 cookie，正在写入 ...
SeewoAutoReply.exe --set-cookie "%CK%"
echo.
echo 正在自检 ...
SeewoAutoReply.exe --doctor
echo.
echo 如果上面显示 cookie 验证成功，就重启一下程序：
echo   先双击 stop.bat，再双击 deploy.bat
echo.
pause
exit /b 0
