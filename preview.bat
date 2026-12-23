@echo off
setlocal

REM Open the packaged Technical Dials with the stock A90 renderer in WSLg.
if "%~1"=="" (
    wsl.exe --cd "%~dp0." --exec bash tools/verification/run_a90_hmi_qemu.sh
) else (
    wsl.exe --cd "%~dp0." --exec bash tools/verification/run_a90_hmi_qemu.sh --windows-folder "%~f1"
)

set "PREVIEW_EXIT=%ERRORLEVEL%"
if not "%PREVIEW_EXIT%"=="0" (
    echo.
    echo Preview stopped. See "Preview on Windows" in README.md for setup.
    pause
)
exit /b %PREVIEW_EXIT%
