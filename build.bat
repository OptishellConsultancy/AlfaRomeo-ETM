@echo off
REM ============================================================================
REM  Alfa Romeo ETM - custom FFC builder (launcher)
REM ----------------------------------------------------------------------------
REM  Opens the build GUI. Pick the stock firmware, its manifest, and the
REM  companion .so, then:
REM    * "Build"              -> integrity-complete UNAUTHENTICATED candidate
REM    * "Build + Sign"       -> + signs with the RSA key you choose
REM                             (blank key field = generated TEST key)
REM
REM  A test key self-verifies but is REJECTED by the vehicle, which trusts only
REM  the OEM key. If you ever held the genuine OEM key, selecting it here would
REM  produce the real build - but there is no owner route to that key.
REM
REM  The actual work runs in WSL (needs: python3+lxml, e2fsprogs, gzip, openssl;
REM  the GUI renders through WSLg on Windows 11).
REM ============================================================================
setlocal

REM Resolve this script's folder to a WSL path.
for /f "usebackq delims=" %%p in (`wsl wslpath -a "%~dp0." 2^>nul`) do set "PROJ=%%p"
if "%PROJ%"=="" (
  echo Could not reach WSL. Install/enable WSL2, then try again.
  pause
  exit /b 1
)

echo Checking dependencies and launching build GUI from %PROJ% ...
wsl.exe -e bash -lic "cd '%PROJ%' && { [ -f ~/.venvs/etm/bin/activate ] && . ~/.venvs/etm/bin/activate; } ; bash tools/packaging/preflight.sh && python3 tools/packaging/ffc_build_gui.py"

if errorlevel 1 (
  echo.
  echo Startup failed. If dependency install was blocked, run this once in WSL:
  echo    sudo apt-get install -y python3-tk e2fsprogs gzip openssl make ^&^& python3 -m pip install lxml
  pause
)
endlocal
