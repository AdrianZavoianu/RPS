@echo off
REM Build script for Results Processing System (RPS)
REM Creates a standalone executable for Windows

echo ========================================
echo  RPS Build Script
echo ========================================
echo.

REM Check if pipenv is available
where pipenv >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo ERROR: pipenv not found. Please install pipenv first.
    echo Run: pip install pipenv
    pause
    exit /b 1
)

echo [1/5] Cleaning previous builds...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
echo Done.
echo.

echo [2/5] Installing locked dependencies...
REM sync installs exactly Pipfile.lock; install could re-lock during a release build
pipenv sync --dev
if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Failed to install dependencies
    pause
    exit /b 1
)
echo Done.
echo.

echo [3/5] Building executable with PyInstaller...
pipenv run pyinstaller --clean RPS.spec
if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Build failed
    pause
    exit /b 1
)
if not exist "dist\RPS\RPS.exe" (
    echo ERROR: Build output not found at dist\RPS\RPS.exe
    pause
    exit /b 1
)
echo Done.
echo.

echo [4/5] Smoke-testing the frozen build...
REM Exchange receipts read the producer version from pyproject.toml beside RPS.exe (RPS.spec)
if not exist "dist\RPS\pyproject.toml" (
    echo ERROR: dist\RPS\pyproject.toml is missing
    pause
    exit /b 1
)
REM Code and dependency identity recorded by RPS.spec (utils/provenance.py)
if not exist "dist\RPS\build-identity.json" (
    echo ERROR: dist\RPS\build-identity.json is missing
    pause
    exit /b 1
)
REM Renders every bundled icon without opening a database; writes verification.json and
REM exits non-zero on any failure. RPS.exe is windowed, so wait for it explicitly.
start "" /wait "dist\RPS\RPS.exe" --verify-icons "build\icon-verification"
if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Icon verification failed, see build\icon-verification\verification.json
    pause
    exit /b 1
)
if not exist "build\icon-verification\verification.json" (
    echo ERROR: Icon verification wrote no report
    pause
    exit /b 1
)
echo Done.
echo.

echo [5/5] Creating distribution package...

REM Get current timestamp for versioning
for /f "tokens=2-4 delims=/ " %%a in ('date /t') do (set mydate=%%c%%a%%b)
for /f "tokens=1-2 delims=/:" %%a in ('time /t') do (set mytime=%%a%%b)
set timestamp=%mydate%_%mytime%

REM Create versioned ZIP file
set output_name=RPS_Build_%timestamp%.zip
powershell -command "Compress-Archive -Path 'dist\RPS\*' -DestinationPath 'dist\%output_name%' -Force"

echo Done.
echo.
echo ========================================
echo  Build Complete!
echo ========================================
echo.
echo Executable location: dist\RPS\RPS.exe
echo Distribution package: dist\%output_name%
echo.
echo To test the application:
echo   1. Navigate to dist\RPS\
echo   2. Run RPS.exe
echo.
echo To deploy to another computer:
echo   1. Copy the entire dist\RPS\ folder
echo   2. Run RPS.exe on the target machine
echo.
pause
