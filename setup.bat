@echo off
REM CM Module System Updater - initial setup script
REM Run this as ADMINISTRATOR (driver install requires admin rights).
REM
REM The official raspberrypi/usbboot repo does NOT build with CMake on Windows.
REM The bundled installer win32\rpiboot_setup.exe installs rpiboot.exe and the
REM required WinUSB driver to "C:\Program Files (x86)\Raspberry Pi".
REM This script clones the repo, runs that installer, then copies the rpiboot
REM runtime into cm_updater\rpiboot\ (relative to main.py) so the app is portable.

REM ====== Self-elevate to administrator (auto UAC prompt) ======
REM Driver install needs admin. If not elevated, relaunch this script elevated.
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting administrator rights...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

setlocal enabledelayedexpansion
cd /d "%~dp0"

echo.
echo ========================================
echo CM Module Updater - Setup
echo ========================================
echo.

REM ====== 0. Detect Python launcher ======
REM On Windows 'python'/'pip' are often hijacked by the Microsoft Store alias,
REM so prefer the official 'py' launcher.
set PY=
py --version >nul 2>&1
if !errorlevel! equ 0 (
    set PY=py
) else (
    python --version >nul 2>&1
    if !errorlevel! equ 0 set PY=python
)
if "!PY!"=="" (
    echo ERROR: Python not found.
    echo Install Python 3 from https://www.python.org/downloads/
    echo and check "Add python.exe to PATH".
    echo.
    pause
    exit /b 1
)
echo Using Python: !PY!
echo.

REM ====== 1. Install Python packages ======
echo [1/3] Installing Python packages...
if exist "%~dp0cm_updater\requirements.txt" (
    !PY! -m pip install -r "%~dp0cm_updater\requirements.txt"
    if !errorlevel! neq 0 (
        echo ERROR: Python package install failed
        pause
        exit /b 1
    )
    !PY! -m pywin32_postinstall -install >nul 2>&1
    echo [OK] Python packages installed
) else (
    echo WARNING: requirements.txt not found
)
echo.

REM ====== 2. Clone usbboot repo ======
echo [2/3] Cloning rpiboot (usbboot) repository...

set RPIBOOT_DIR=%~dp0cm_updater\bin\usbboot
set RPIBOOT_INSTALLER=%RPIBOOT_DIR%\win32\rpiboot_setup.exe

if not exist "%RPIBOOT_DIR%" (
    git clone --depth=1 https://github.com/raspberrypi/usbboot "%RPIBOOT_DIR%"
    if !errorlevel! neq 0 (
        echo ERROR: repository clone failed. Check your internet connection.
        pause
        exit /b 1
    )
    echo [OK] repository cloned
) else (
    echo repository already present: %RPIBOOT_DIR%
)

if not exist "%RPIBOOT_INSTALLER%" (
    echo ERROR: installer not found:
    echo   %RPIBOOT_INSTALLER%
    echo The clone may be corrupt. Delete cm_updater\bin and run again.
    pause
    exit /b 1
)
echo.

REM ====== 3. Run official installer (WinUSB driver) ======
echo [3/3] Running rpiboot installer...
echo (Installs the WinUSB driver needed to detect the CM module.)
echo (Allow the driver installation window if it appears.)
echo.

set INSTALLED_DIR=%ProgramFiles(x86)%\Raspberry Pi
set INSTALLED_EXE=%INSTALLED_DIR%\rpiboot.exe

REM /S = NSIS silent install. Driver prompt may still appear separately.
"%RPIBOOT_INSTALLER%" /S
REM Wait a bit for the (possibly async) install to finish
ping -n 6 127.0.0.1 >nul

if not exist "%INSTALLED_EXE%" (
    echo WARNING: rpiboot.exe not found after silent install. Trying interactive install...
    echo Please complete the setup wizard.
    "%RPIBOOT_INSTALLER%"
)

if not exist "%INSTALLED_EXE%" (
    echo ERROR: could not verify rpiboot installation.
    echo Expected: %INSTALLED_EXE%
    echo Try running the installer manually: %RPIBOOT_INSTALLER%
    pause
    exit /b 1
)

REM ---- Copy runtime to app-relative folder cm_updater\rpiboot\ (bundle) ----
set BUNDLE_DIR=%~dp0cm_updater\rpiboot
echo.
echo Copying rpiboot runtime to app-relative path: %BUNDLE_DIR%
if not exist "%BUNDLE_DIR%" mkdir "%BUNDLE_DIR%"
xcopy "%INSTALLED_DIR%\*" "%BUNDLE_DIR%\" /E /I /Y /Q >nul
if exist "%RPIBOOT_DIR%\win32\cygwin1.dll" copy /Y "%RPIBOOT_DIR%\win32\cygwin1.dll" "%BUNDLE_DIR%\" >nul
if exist "%RPIBOOT_DIR%\win32\cygusb-1.0.dll" copy /Y "%RPIBOOT_DIR%\win32\cygusb-1.0.dll" "%BUNDLE_DIR%\" >nul

set BUNDLE_EXE=%BUNDLE_DIR%\rpiboot.exe
if not exist "%BUNDLE_EXE%" (
    echo ERROR: failed to copy rpiboot.exe into bundle folder: %BUNDLE_EXE%
    pause
    exit /b 1
)

echo [OK] rpiboot installed and bundled
echo.
echo ========================================
echo Setup complete!
echo ========================================
echo.
echo rpiboot.exe (app-relative path used by the program):
echo   %BUNDLE_EXE%
echo.
echo For distribution: ship the cm_updater\rpiboot\ folder with the app.
echo (The WinUSB driver still needs a one-time install on each target PC.)
echo.
echo Next: run the GUI as administrator
echo   !PY! cm_updater\main.py
echo.

pause
exit /b 0
