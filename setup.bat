@echo off
REM CM 모듈 시스템 업데이터 - 초기 설정 및 rpiboot 빌드 스크립트
REM Windows에서 관리자 권한으로 실행하세요

setlocal enabledelayedexpansion
cd /d "%~dp0"

echo.
echo ========================================
echo CM 모듈 업데이터 - 초기 설정
echo ========================================
echo.

REM ====== 1. Python 패키지 설치 ======
echo [1/4] Python 패키지 설치 중...
if exist "%~dp0\cm_updater\requirements.txt" (
    pip install -r "%~dp0\cm_updater\requirements.txt"
    if !errorlevel! neq 0 (
        echo.
        echo ERROR: Python 패키지 설치 실패
        pause
        exit /b 1
    )
    echo [OK] Python 패키지 설치 완료
) else (
    echo WARNING: requirements.txt를 찾을 수 없습니다
)

echo.

REM ====== 2. CMake 설치 여부 확인 ======
echo [2/4] CMake 확인 중...
cmake --version >nul 2>&1
if !errorlevel! neq 0 (
    echo.
    echo ERROR: CMake이 설치되지 않았습니다.
    echo Windows용 CMake를 설치하세요: https://cmake.org/download/
    echo 또는 chocolatey 사용: choco install cmake
    echo.
    pause
    exit /b 1
)
echo [OK] CMake 설치됨

echo.

REM ====== 3. rpiboot 클론 및 빌드 ======
echo [3/4] rpiboot 저장소 클론 및 빌드 중...
echo (이 단계는 몇 분 소요될 수 있습니다)
echo.

set RPIBOOT_DIR=%~dp0cm_updater\bin\usbboot
set RPIBOOT_BUILD=%RPIBOOT_DIR%\build

if not exist "%RPIBOOT_DIR%" (
    echo rpiboot 저장소 클론 중...
    git clone --depth=1 https://github.com/raspberrypi/usbboot "%RPIBOOT_DIR%"
    if !errorlevel! neq 0 (
        echo.
        echo ERROR: rpiboot 저장소 클론 실패
        echo 인터넷 연결을 확인하세요.
        echo.
        pause
        exit /b 1
    )
    echo [OK] rpiboot 저장소 클론 완료
) else (
    echo rpiboot 이미 클론됨: %RPIBOOT_DIR%
)

echo.

if not exist "%RPIBOOT_BUILD%" (
    echo 빌드 디렉토리 생성 중...
    mkdir "%RPIBOOT_BUILD%"
)

echo CMake 빌드 구성 중...
cd /d "%RPIBOOT_BUILD%"
cmake .. -G "Visual Studio 17 2022"
if !errorlevel! neq 0 (
    echo.
    echo WARNING: Visual Studio 2022로 빌드 실패
    echo MinGW 사용 시도 중...
    echo.
    cmake .. -G "MinGW Makefiles"
    if !errorlevel! neq 0 (
        echo.
        echo ERROR: CMake 구성 실패
        echo Visual Studio 또는 MinGW가 필요합니다.
        echo https://visualstudio.microsoft.com/ 또는 https://www.mingw-w64.org/
        echo.
        pause
        exit /b 1
    )
    echo cmake --build . --config Release
    cmake --build . --config Release
) else (
    echo cmake --build . --config Release
    cmake --build . --config Release
)

if !errorlevel! neq 0 (
    echo.
    echo ERROR: rpiboot 빌드 실패
    echo 콘솔 출력을 확인하세요.
    echo.
    pause
    exit /b 1
)

echo [OK] rpiboot 빌드 완료

echo.

REM ====== 4. rpiboot.exe 위치 확인 ======
echo [4/4] 빌드 결과 확인 중...

set RPIBOOT_EXE_RELEASE=%RPIBOOT_BUILD%\Release\rpiboot.exe
set RPIBOOT_EXE_BUILD=%RPIBOOT_BUILD%\rpiboot.exe

if exist "%RPIBOOT_EXE_RELEASE%" (
    set RPIBOOT_EXE=%RPIBOOT_EXE_RELEASE%
) else if exist "%RPIBOOT_EXE_BUILD%" (
    set RPIBOOT_EXE=%RPIBOOT_EXE_BUILD%
) else (
    echo.
    echo WARNING: rpiboot.exe를 찾을 수 없습니다
    echo 다음 위치를 확인하세요:
    echo   - %RPIBOOT_BUILD%\Release\rpiboot.exe
    echo   - %RPIBOOT_BUILD%\rpiboot.exe
    echo   - %RPIBOOT_BUILD%\Debug\rpiboot.exe
    echo.
    pause
    exit /b 1
)

echo [OK] rpiboot.exe 찾음: %RPIBOOT_EXE%

echo.
echo ========================================
echo 설정 완료!
echo ========================================
echo.
echo rpiboot.exe 경로:
echo   %RPIBOOT_EXE%
echo.
echo 다음 단계:
echo   1. cm_updater/main.py를 관리자 권한으로 실행
echo   2. GUI에서 위의 rpiboot.exe 경로를 지정
echo.
echo 실행: python cm_updater/main.py
echo.

pause
exit /b 0
