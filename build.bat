@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"

echo ============================================================
echo   SeewoAutoReply - 一键安装依赖 + PyInstaller 打包
echo ============================================================
echo.

REM ---------- 1. 找 Python ----------
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo [错误] 未检测到 Python，请先安装 Python 3.9+ 并勾选 Add to PATH。
    echo        下载: https://www.python.org/downloads/windows/
    pause
    exit /b 1
)
echo [环境] 解释器: %PY%
%PY% --version

REM ---------- 2. 虚拟环境 ----------
if not exist ".venv\Scripts\python.exe" (
    echo.
    echo [1/4] 创建虚拟环境 .venv ...
    %PY% -m venv .venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败。
        pause
        exit /b 1
    )
) else (
    echo.
    echo [1/4] 复用已有虚拟环境 .venv
)
set "VPY=.venv\Scripts\python.exe"

REM ---------- 3. 依赖 ----------
echo.
echo [2/4] 安装依赖 requests / pyinstaller / truststore ...
"%VPY%" -m pip install --upgrade pip --disable-pip-version-check -q
"%VPY%" -m pip install --disable-pip-version-check -q requests pyinstaller truststore -i https://pypi.tuna.tsinghua.edu.cn/simple
if errorlevel 1 (
    echo [提示] 清华镜像失败，改用默认源重试...
    "%VPY%" -m pip install --disable-pip-version-check requests pyinstaller truststore
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请检查网络或代理。
        pause
        exit /b 1
    )
)

REM ---------- 4. 打包 ----------
echo.
echo [3/4] PyInstaller 打包中（首次约 30-90 秒）...
"%VPY%" -m PyInstaller --noconfirm --clean --onefile --console --name SeewoAutoReply --distpath dist --workpath build --specpath build seewo_autoreply.py
if errorlevel 1 (
    echo [错误] 打包失败，请查看上方输出。
    pause
    exit /b 1
)

if not exist "dist\SeewoAutoReply.exe" (
    echo [错误] 未生成 dist\SeewoAutoReply.exe
    pause
    exit /b 1
)

REM ---------- 5. 收尾 ----------
echo.
echo [4/4] 复制到当前目录 ...
copy /y "dist\SeewoAutoReply.exe" ".\SeewoAutoReply.exe" >nul

echo.
echo ============================================================
echo   打包完成: %cd%\SeewoAutoReply.exe
echo.
echo   首次使用：
echo     1) 双击 SeewoAutoReply.exe 跑一次，同目录会生成 config.json
echo     2) 编辑 config.json 填入 deepseek_api_key（必须），确认 cookie 有效
echo     3) 再次双击运行；日志看同目录 run.log
echo   开机自启（可选）：
echo     SeewoAutoReply.exe --install-autostart
echo ============================================================
echo.
pause
