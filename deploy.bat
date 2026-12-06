@echo off
chcp 936 >nul
setlocal EnableExtensions
cd /d "%~dp0"

set "PROFILE=%~1"
set "PROF_ARG="
if not "%PROFILE%"=="" set PROF_ARG=--profile "%PROFILE%"
if "%PROFILE%"=="" set PROFILE=default

echo ============================================================
echo   SeewoAutoReply 部署到本机   账号: %PROFILE%
echo ============================================================
echo.

if not exist "SeewoAutoReply.exe" (
    echo [错误] 同目录找不到 SeewoAutoReply.exe，请把整个文件夹一起拷过来。
    pause
    exit /b 1
)

echo [0/5] 结束本账号可能残留的旧进程（不影响其它账号）...
SeewoAutoReply.exe %PROF_ARG% --stop
chcp 936 >nul
ping -n 3 127.0.0.1 >nul

echo.
echo [1/5] 自检（cookie / 留言接口 / DeepSeek / 时间）...
SeewoAutoReply.exe %PROF_ARG% --doctor > doctor.txt 2>&1
chcp 936 >nul
set DOCTOR_RC=%errorlevel%
type doctor.txt
if not "%DOCTOR_RC%"=="0" (
    echo.
    echo [注意] 自检有未通过项（见上面 [!!]），建议先处理；不处理也会继续启动。
    echo        新账号第一次用，先跑这三条：
    echo          SeewoAutoReply.exe %PROF_ARG% --set-cookie
    echo          SeewoAutoReply.exe %PROF_ARG% --set school_uid=... --set class_uid=... --set parent_uid=... --set child_uid=...
    echo          SeewoAutoReply.exe %PROF_ARG% --set-key
    echo.
)

echo.
echo [2/5] 关闭交流电待机 / 休眠（无人值守必须）
powercfg /change standby-timeout-ac 0 >nul 2>nul
powercfg /change hibernate-timeout-ac 0 >nul 2>nul
powercfg /change disk-timeout-ac 0 >nul 2>nul
if errorlevel 1 (
    echo       设置失败（可能需要管理员），请手动到电源选项里把"睡眠"设为"从不"
) else (
    echo       已设为：接电源时永不睡眠
)

echo.
echo [3/5] 注册开机自启（当前用户，指向看门狗）
SeewoAutoReply.exe %PROF_ARG% --install-autostart
chcp 936 >nul

echo.
echo [4/5] 启动看门狗（工作进程崩溃会自动重启）
start "" "SeewoAutoReply.exe" --watchdog %PROF_ARG%
ping -n 7 127.0.0.1 >nul

echo.
echo [5/5] 核对运行状态 ...
set "LOGFILE=%cd%\run.log"
if not "%PROFILE%"=="default" set "LOGFILE=%cd%\profiles\%PROFILE%\run.log"
if exist "%LOGFILE%" (
    echo       [OK] 账号 %PROFILE% 已在后台运行
    echo            日志: %LOGFILE%
) else (
    echo       [注意] 没看到日志文件: %LOGFILE%
    echo            请把同目录的 doctor.txt 发给所有者
)

echo.
echo ============================================================
echo   部署完成（账号: %PROFILE%）
echo     停止:   双击 stop.bat 或 stop.bat %PROFILE%
echo     自检:   SeewoAutoReply.exe %PROF_ARG% --doctor
echo     观察:   SeewoAutoReply.exe %PROF_ARG% --watch
echo ============================================================
echo.
pause
exit /b 0
