@echo off
setlocal
cd /d "%~dp0"
set "PIPENV_PIPFILE=%~dp0Pipfile"
set "PIPENV_IGNORE_VIRTUALENVS=1"
pipenv run python src\main.py %*
set "rps_exit=%errorlevel%"
if not "%rps_exit%"=="0" pause
exit /b %rps_exit%
